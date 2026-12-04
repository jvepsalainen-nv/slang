"""Install and audit the Windows full-suite device-order experiment on isolated stock/ported trees."""

import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import json
from pathlib import Path
import re
import shlex
import subprocess
import tempfile


REVIEW = Path(__file__).resolve().parents[1] / "slang-test-cpp/review"
CPP_HEADER = REVIEW / "tot-device-order/device-order.h"
CACHE = "tools/render-test/slang-test-device-cache.cpp"
SHARED = '#include "../slang-test/device-order.h"\n'
GRAPHICS = {1, 2, 3, 4, 7}


def replace(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f"Expected exactly one source anchor: {old[:120]}")
    return source.replace(old, new)


def install(tree):
    tree = tree.resolve()
    files = {}

    def edit(path, edits):
        source = (tree / path).read_text(encoding="utf-8")
        for before, after in edits:
            source = replace(source, before, after)
        files[path] = SHARED + source

    header = tree / "tools/slang-test/device-order.h"
    if header.exists():
        raise ValueError(f"Instrumented source tree already exists at {tree}")
    check = """    if (!DeviceOrder::apply(files, context->options.explicitTestOrder || context->options.shuffleTests))
    {
        TestReporter::TestScope scope(context->getTestReporter(), "device-order-input");
        context->getTestReporter()->addResult(TestResult::Fail);
        return;
    }

"""
    args = "    args.toolName = exeName;\n    args.args = inCmdLine.m_args;"
    edit(
        "tools/slang-test/slang-test-main.cpp",
        [
            (
                "SlangResult innerMain(int argc, char** argv)\n{",
                "SlangResult innerMain(int argc, char** argv)\n{\n    if (!DeviceOrder::begin()) return SLANG_FAIL;",
            ),
            (
                "    // Diagnostic tests validate front-end diagnostics",
                "    DeviceOrder::FileScope deviceFile(filePath.getBuffer(), testName.getBuffer(), context->isRetry, context->isExecuting(), slangTestThreadIndex);\n    // Diagnostic tests validate front-end diagnostics",
            ),
            (
                args,
                args
                + """
    if (DeviceOrder::file && exeName == "render-test")
    {
        args.args.add("--slang-tot-device-owner");
        args.args.add(DeviceOrder::file);
        args.args.add(DeviceOrder::test);
    }""",
            ),
            (
                "    auto processFile = [&](String file)",
                check + "    auto processFile = [&](String file)",
            ),
        ],
    )
    main = "tools/slang-test/slang-test-main.cpp"
    files[main] = replace(
        files[main], SHARED, SHARED + "extern thread_local int slangTestThreadIndex;\n"
    )
    coord = "tools/slang-test-cpp/coordinator.cpp"
    if (tree / coord).is_file():
        block = (
            '    {\n        TestReporter::SuiteScope suite(reporter, "tests");\n        dispatch('
        )
        edit(
            coord,
            [
                (
                    block,
                    "    if (!DeviceOrder::apply(files, options.explicitTestOrder || options.shuffleTests)) return SLANG_FAIL;\n"
                    + block,
                )
            ],
        )
    start = "SlangResult TestServer::init(int argc, const char* const* argv)\n{"
    edit(
        "tools/test-server/test-server-main.cpp",
        [(start, start + "\n    DeviceOrder::markWorker(argc, argv);")],
    )
    start = "    SlangResult res = SLANG_FAIL;\n    try\n    {\n        res = _innerMain"
    edit(
        "tools/render-test/render-test-main.cpp",
        [
            (
                start,
                "    DeviceOrder::enterRenderer(inArgc, inArgv, session.get() != sharedSession);\n"
                + start,
            )
        ],
    )
    # Reuse only the validated renderer observation hunks. The placement scheduler is a separate experiment.
    patch = (REVIEW / "gpu-worker-placement/placement-and-telemetry.patch").read_bytes()
    with tempfile.TemporaryDirectory() as temp:
        dest = Path(temp) / CACHE
        dest.parent.mkdir(parents=True)
        dest.write_text((tree / CACHE).read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
        subprocess.run(
            ["git", "apply", "--no-index", "--include=" + CACHE, "--whitespace=nowarn", "-"],
            input=patch.replace(b"\r\n", b"\n"),
            cwd=temp,
            check=True,
        )
        src = dest.read_text(encoding="utf-8")
    start = """        const wchar_t* directory = _wgetenv(L"SLANG_GPU_CACHE_TRACE_DIR");
        if (!directory || !*directory)
            return std::ofstream{};"""
    src = replace(
        src,
        start,
        """        if (!DeviceOrder::directWorker()) return std::ofstream{};
        const auto directory = std::filesystem::path(DeviceOrder::env(L"SLANG_TOT_DEVICE_RUN_DIR")) / L"cache";""",
    )
    start = "    key.slangGlobalSession = desc.slang.slangGlobalSession;"
    src = replace(src, start, start + "\n    DeviceOrder::observe(key);")
    files[CACHE] = SHARED + src
    files["tools/slang-test/device-order.h"] = CPP_HEADER.read_text(encoding="utf-8")
    for path, content in files.items():
        (tree / path).write_text(content, encoding="utf-8", newline="\n")
    print("Installed device-order instrumentation in", tree, "with", len(files), "source files")


TEST_LINE = re.compile(r"^[ \t]*//+[ \t]*(?:DISABLE_)?TEST(?=[:(])", re.M)
DIRECTIVE = re.compile(
    r"^[ \t]*//+[ \t]*(?:DISABLE_)?TEST(?:\([^()\r\n]*\))?[ \t]*:[ \t]*([^\r\n]*)", re.M
)
EXTERNAL_INPUT = re.compile(
    r"^\s*(?:#\s*(?:include|import)\b|(?:public\s+|__exported\s+)?(?:import|__include|implementing)\b)|\.slang-module\b|\.actual\b|\bfile(?:name)?\s*=",
    re.I | re.M,
)
COMPUTE = re.compile(r"COMPARE_COMPUTE(?:_EX)?(?:\(([^()]*)\))?\s*:\s*(.*)")
FLAGS = {
    "-compute",
    "-slang",
    "-dx11",
    "-dx12",
    "-vk",
    "-wgpu",
    "-cuda",
    "-cpu",
    "-llvm",
    "-metal",
    "-output-using-type",
    "-emit-spirv-directly",
    "-emit-spirv-via-glsl",
    "-shaderobj",
    "-g0",
    "-enable-debug-layers",
    "-dx12-experimental",
    "-use-dxbc",
    "-no-default-entry-point",
}
VALUE_FLAGS = {"-profile", "-capability", "-entry", "-nvapi-slot"}
OUTPUT_NAME = re.compile(
    r"([\w.\-]+\.(?:slang|hlsl|glsl))(?:\.[\w-]+){0,4}\.(?:actual|expected|out)\b", re.I
)


def vetted_file(text):
    lines = DIRECTIVE.findall(text)
    if not lines or len(lines) != len(TEST_LINE.findall(text)) or EXTERNAL_INPUT.search(text):
        return False
    for line in lines:
        test = COMPUTE.fullmatch(line)
        if not test:
            return False
        if test[1] and any(
            k.strip().split("=", 1)[0] not in {"targets", "filecheck-buffer"}
            for k in test[1].split(",")
        ):
            return False
        try:
            args = iter(shlex.split(test[2]))
            for arg in args:
                if arg in FLAGS:
                    continue
                if arg in VALUE_FLAGS and re.fullmatch(r"[a-zA-Z0-9_+,.-]+", next(args, "")):
                    continue
                if arg == "-Xslang" and next(args, "") in {
                    "-matrix-layout-column-major",
                    "-matrix-layout-row-major",
                }:
                    continue
                return False
        except ValueError:
            return False
    return True


def order_table(arm):
    rows = []
    with (arm / "order.tsv").open(encoding="ascii", newline="") as stream:
        for original, final, rank, encoded in csv.reader(stream, delimiter="\t"):
            path = bytes.fromhex(encoded).decode("utf-8")
            rows.append((int(original), int(final), int(rank), path))
    n = len(rows)
    if (
        not n
        or sorted(r[0] for r in rows) != list(range(n))
        or [r[1] for r in rows] != list(range(n))
        or len({r[3] for r in rows}) != n
    ):
        raise ValueError(f"Not a file permutation at {arm}")
    return rows


def calibrate(tree, arm, manifest):
    native = order_table(arm)
    if any(old != new or rank != -1 for old, new, rank, _ in native):
        raise ValueError("Calibration must use the normal stock order")
    paths = {r[3] for r in native}
    streams = defaultdict(list)
    seen_pid = defaultdict(set)
    for trace in sorted((arm / "keys").glob("*.tsv")):
        with trace.open(encoding="ascii", newline="") as stream:
            for (
                file,
                test,
                private,
                api,
                v,
                ray,
                profile,
                flags,
                matrix,
                nvapi,
                experimental,
            ) in csv.reader(stream, delimiter="\t"):
                name = bytes.fromhex(file).decode("utf-8")
                if name not in paths:
                    raise ValueError(f"Unexpected owning file {name}")
                seen_pid[name].add(trace.name)
                key = (
                    int(api),
                    int(v),
                    int(ray),
                    bytes.fromhex(profile).decode(),
                    int(flags),
                    int(matrix),
                    int(nvapi),
                    int(experimental),
                )
                streams[name].append((bool(int(private)), key, bytes.fromhex(test).decode("utf-8")))
    if not streams:
        raise ValueError("No direct-worker descriptors observed")
    # Pure compute handlers use per-file implicit outputs. Pin any candidate whose derived
    # filenames also appear in another discovered source, including explicit test CLI directives.
    external_readers = set()
    for name in paths:
        if Path(name).is_absolute() or ".." in Path(name).parts:
            raise ValueError(f"Non-relative discovered file {name}")
        source = tree / name
        if not source.is_file():
            continue
        with source.open("rb") as f:
            if b"\0" in f.read(1024):
                continue
        contents = source.read_text(encoding="utf-8", errors="replace")
        external_readers.update(x.casefold() for x in OUTPUT_NAME.findall(contents))
    excluded = Counter()
    eligible = {}
    for name, calls in sorted(streams.items()):
        src = tree / name
        if not src.is_file():
            reason = "source unavailable"
        elif any(private for private, _, _ in calls):
            reason = "private global session"
        elif len(seen_pid[name]) != 1:
            reason = "multiple worker generations"
        elif not any(key[0] in GRAPHICS for _, key, _ in calls):
            reason = "no cached graphics backend"
        elif src.name.casefold() in external_readers:
            reason = "referenced output basename"
        elif src.suffix.casefold() != ".slang" or not vetted_file(
            src.read_text(encoding="utf-8", errors="replace")
        ):
            reason = "handler, inputs or arguments outside independent compute subset"
        else:
            seq = tuple(key for _, key, _ in calls if key[0] in GRAPHICS)
            eligible[name] = dict(
                sequence=seq,
                observed_invocations=len(calls),
                source_sha256=hashlib.sha256(src.read_bytes()).hexdigest(),
            )
            continue
        excluded[reason] += 1
    if not eligible:
        raise ValueError("No independent GPU groups qualified")
    sequences = {seq: i for i, seq in enumerate(sorted({r["sequence"] for r in eligible.values()}))}
    for r in eligible.values():
        r["rank"] = sequences[r["sequence"]]
    manifest.write_text(
        "".join(f"{name.encode().hex()}\t{r['rank']}\n" for name, r in sorted(eligible.items())),
        encoding="ascii",
        newline="\n",
    )
    report = dict(
        total_discovered=len(paths),
        files_observed=len(streams),
        eligible=len(eligible),
        unique_sequences=len(sequences),
        excluded_observed=dict(excluded),
        unobserved=len(paths - streams.keys()),
        manifest_sha256=hashlib.sha256(manifest.read_bytes()).hexdigest(),
        files=eligible,
    )
    manifest.with_suffix(manifest.suffix + ".json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    print(
        "Eligible",
        len(eligible),
        "of",
        len(paths),
        "enumerated files;",
        len(sequences),
        "key sequences",
    )


def file_ranks(manifest):
    ranks = {}
    if manifest:
        for line in manifest.read_text(encoding="ascii").splitlines():
            path, rank = line.split("\t")
            ranks[bytes.fromhex(path).decode()] = int(rank)
    return ranks


def actual_starts(arm, rows, ranks):
    seen = set()
    threads = []
    totals = Counter()
    position = {r[3]: r[1] for r in rows}
    for path in sorted((arm / "starts").glob("*.tsv")):
        counts = Counter()
        previous = None
        slots = set()
        last_stamp = -1
        with path.open(encoding="ascii", newline="") as stream:
            for stamp, encoded, test, slot in csv.reader(stream, delimiter="\t"):
                name = bytes.fromhex(encoded).decode("utf-8")
                slots.add(int(slot))
                if int(stamp) < last_stamp or name not in position or not bytes.fromhex(test):
                    raise ValueError(f"Invalid file-start observation at {path}")
                last_stamp = int(stamp)
                seen.add(name)
                counts["starts"] += 1
                counts["eligible_starts"] += int(name in ranks)
                if previous is not None:
                    counts["adjacent_planned_backsteps"] += int(position[name] < position[previous])
                    if name in ranks and previous in ranks:
                        counts["adjacent_eligible_pairs"] += 1
                        counts["adjacent_equal_sequence_ranks"] += int(
                            ranks[name] == ranks[previous]
                        )
                previous = name
        totals.update(counts)
        threads.append(dict(trace=path.name, slots=sorted(slots), counts=dict(counts)))
    if not seen:
        raise ValueError(f"No actual file starts recorded at {arm}")
    return dict(
        unique_files=len(seen),
        unique_eligible_files=len(seen & ranks.keys()),
        totals=dict(totals),
        threads=threads,
    )


def audit(arm, manifest=None, reference_manifest=None):
    rows = order_table(arm)
    ranks = file_ranks(manifest)
    old = [r[3] for r in sorted(rows)]
    ready = iter(sorted((p for p in old if p in ranks), key=ranks.get))
    expected = [next(ready) if p in ranks else p for p in old]
    if [r[3] for r in rows] != expected or any(r[2] != ranks.get(r[3], -1) for r in rows):
        raise ValueError(f"Order proof differs from stable eligible-only permutation in {arm}")
    counts = Counter()
    changes = []
    processes = []
    for trace in sorted((arm / "cache").glob("*.csv")):
        totals = Counter()
        live = {}
        peak = 0
        with trace.open(newline="") as stream:
            for stamp, activity, api, idx, size, status in csv.reader(stream):
                stamp, api, idx, size, status = map(int, (stamp, api, idx, size, status))
                previous = sum(a in GRAPHICS for a in live.values())
                if activity == "create":
                    if status or idx in live:
                        raise ValueError(trace)
                    live[idx] = api
                elif activity == "hit":
                    if live[idx] != api:
                        raise ValueError(trace)
                elif activity == "evict":
                    if live.pop(idx) != api:
                        raise ValueError(trace)
                elif activity == "clear":
                    live.clear()
                elif activity != "failed":
                    raise ValueError(activity)
                if size != len(live):
                    raise ValueError(trace)
                if api in GRAPHICS:
                    totals[activity] += 1
                held = sum(a in GRAPHICS for a in live.values())
                peak = max(peak, held)
                changes.append((stamp, held - previous))
        counts.update(totals)
        processes.append(
            dict(
                trace=trace.name,
                pid=int(trace.name.split("-")[0]),
                cache=dict(totals),
                peak_graphics=peak,
                uncleared=len(live),
            )
        )
    held = peak = entry_nanoseconds = 0
    last_stamp = 0
    for stamp, delta in sorted(changes):
        entry_nanoseconds += held * (stamp - last_stamp)
        held += delta
        peak = max(held, peak)
        last_stamp = stamp
    # A worker lost with a live entry has no observed release time.
    incomplete = any(worker["uncleared"] for worker in processes)
    return dict(
        discovered=len(rows),
        eligible=sum(r[2] >= 0 for r in rows),
        moved=sum(r[0] != r[1] for r in rows),
        graphics_cache=dict(counts),
        observed_peak_graphics_entries=peak,
        workers=processes,
        actual_starts=actual_starts(
            arm, rows, file_ranks(reference_manifest) if reference_manifest else ranks
        ),
        aggregate_peak_is_upper_bound=incomplete,
        graphics_entry_seconds=None if incomplete else entry_nanoseconds / 1e9,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="action", required=True)
    for action, names in (
        ("install", ["tree"]),
        ("calibrate", ["tree", "arm", "manifest"]),
        ("audit", ["arm"]),
    ):
        sub = subs.add_parser(action)
        for name in names:
            sub.add_argument(name, type=Path)
        if action == "audit":
            sub.add_argument("--manifest", type=Path)
            sub.add_argument("--reference-manifest", type=Path)
    a = parser.parse_args()
    if a.action == "install":
        install(a.tree)
    elif a.action == "calibrate":
        calibrate(a.tree, a.arm, a.manifest)
    else:
        print(json.dumps(audit(a.arm, a.manifest, a.reference_manifest), indent=2))
