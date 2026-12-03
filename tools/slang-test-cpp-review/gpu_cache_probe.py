"""Use two real Windows test servers to measure retained GPU resources after an acknowledged render."""

import argparse
from contextlib import ExitStack
import ctypes
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

from archive_evidence import digest
from replay_trial_review import read, save


APIS = ("dx11", "dx12", "vk", "wgpu")
ORDER = ("on", "off", "off", "on", "on", "off")
SHADER = "tests/compute/simple.slang"
BASE = "783706505ad5635cde24d2f59e6f393bc52d4e95"


class Worker:
    def __init__(self, resources, directory, source, server):
        directory.mkdir()
        self.directory = directory
        shutil.copyfile(source, directory / "simple.slang")
        stderr = resources.enter_context((directory / "worker.stderr").open("xb"))
        self.inputs = resources.enter_context((directory / "requests.bin").open("xb"))
        self.outputs = resources.enter_context((directory / "replies.bin").open("xb"))
        self.process = subprocess.Popen(
            [server, "-parent-pid", str(os.getpid()), "-blocking-stdin"],
            cwd=directory,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=stderr,
        )
        resources.callback(self.close)
        self.ordinal = 0

    def close(self):
        if self.process.poll() is None:
            self.process.kill()
        self.process.wait(timeout=15)
        self.process.stdin.close()
        self.process.stdout.close()

    def send(self, method, params):
        self.ordinal += 1
        body = json.dumps(
            dict(jsonrpc="2.0", id=self.ordinal, method=method, params=params)
        ).encode()
        packet = f"Content-Length: {len(body)}\r\n\r\n".encode() + body
        self.inputs.write(packet)
        self.inputs.flush()
        self.process.stdin.write(packet)
        self.process.stdin.flush()

    def render(
        self, api, cache, column_major, phase, expected, adapter, *, output_name=None, extra_args=()
    ):
        # A fresh output is essential. A prior successful dispatch cannot satisfy this one.
        output = self.directory / (output_name or f"result-{self.ordinal + 1}.txt")
        if output.exists():
            raise ValueError(f"Existing output at {output}")
        args = [
            "simple.slang",
            "-" + api,
            "-slang",
            "-compute",
            "-show-adapter-info",
            "-o",
            output.name,
        ]
        if cache:
            args.append("-cache-rhi-device")
        if column_major:
            args += ["-Xslang", "-matrix-layout-column-major"]
        args.extend(extra_args)
        start = time.monotonic()
        self.send("tool", dict(toolName="render-test", args=args))
        pipe = self.process.stdout
        header = pipe.readline(4096)
        self.outputs.write(header)
        length = re.fullmatch(rb"Content-Length:\s*(\d+)\r\n", header, re.I)
        if not length or not 0 < int(length[1]) <= 16 * 1024**2:
            raise ValueError(f"Invalid frame header from {self.process.pid}: {header!r}")
        separator = pipe.readline(4096)
        self.outputs.write(separator)
        if separator != b"\r\n":
            raise ValueError(f"Invalid frame separator {separator!r}")
        raw = pipe.read(int(length[1]))
        self.outputs.write(raw)
        self.outputs.flush()
        if len(raw) != int(length[1]):
            raise EOFError(f"Truncated reply from {self.process.pid}")
        reply = json.loads(raw)
        if reply.get("jsonrpc") != "2.0" or reply.get("id") != self.ordinal or "error" in reply:
            raise ValueError(f"Unmatched tool response {reply}")
        result = reply["result"]
        devices = re.findall(r"^Using graphics adapter: ([^\r\n]+)", result["stdOut"], re.M)
        words = output.read_text().splitlines() if output.is_file() else []
        passed = (
            result["returnCode"] == result["result"] == 0
            and len(devices) == 1
            and adapter.casefold() in devices[0].casefold()
            and words == expected
        )
        return dict(
            role=self.directory.name,
            pid=self.process.pid,
            phase=phase,
            ordinal=self.ordinal,
            api=api,
            cache=cache,
            column_major=column_major,
            args=args,
            result=result,
            adapter=devices,
            output_words=words,
            passed=passed,
            wall_s=time.monotonic() - start,
        )

    def quit(self):
        self.send("quit", {})
        self.process.stdin.close()
        # Native quit is a call with no response. Capture unexpected trailing bytes verbatim.
        tail = self.process.stdout.read()
        self.outputs.write(tail)
        self.outputs.flush()
        code = self.process.wait(timeout=30)
        if code or tail:
            raise ValueError(
                f"Worker {self.process.pid} quit with exit {code} and {len(tail)} extra bytes"
            )


def memory_sample(telemetry, workers):
    pids = [w.process.pid for w in workers if w.process.poll() is None]
    samples = []
    for _ in range(3):
        time.sleep(0.5)
        samples.append(telemetry.sample())
    query = " OR ".join(f"Name LIKE 'pid_{pid}[_]%'" for pid in pids)
    command = (
        "$ErrorActionPreference='Stop'; "
        "ConvertTo-Json -Compress -InputObject @(Get-CimInstance "
        f'-ClassName Win32_PerfRawData_GPUPerformanceCounters_GPUProcessMemory -Filter "{query}" | '
        "Select-Object Name,DedicatedUsage,SharedUsage,TotalCommitted)"
    )
    wddm = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", command],
        capture_output=True,
        text=True,
        timeout=30,
    )
    objects = json.loads(wddm.stdout or "[]") if not wddm.returncode else []
    return dict(pids=pids, nvml=samples, wddm_by_process=objects, wddm_error=wddm.stderr.strip())


def run_round(args):
    from windows_telemetry import Telemetry

    expected = (args.root / "expected.txt").read_text().splitlines()
    server = args.corrected / "fixed/build/Release/bin/test-server.exe"
    directory = args.root / args.round
    cached = args.round.endswith("-on")
    trace = dict(cache=cached, renders=[], measurements={})
    with ExitStack() as stack:
        telemetry = Telemetry()
        stack.callback(telemetry.close)
        if telemetry.lib:
            driver = ctypes.create_string_buffer(96)
            if telemetry.lib.nvmlSystemGetDriverVersion(driver, len(driver)) == 0:
                trace["driver"] = driver.value.decode()
        a = Worker(stack, directory / "A", args.root / "simple.slang", server)
        b = Worker(stack, directory / "B", args.root / "simple.slang", server)
        trace["pids"] = dict(A=a.process.pid, B=b.process.pid)

        def capture(phase):
            trace["measurements"][phase] = memory_sample(telemetry, [a, b])
            save(directory / "observations.json", trace)

        def dispatch(worker, phase, cache=False, column_major=False):
            for api in APIS:
                trace["renders"].append(
                    worker.render(api, cache, column_major, phase, expected, args.adapter)
                )
                save(directory / "observations.json", trace)

        dispatch(b, "baseline")
        capture("baseline")
        dispatch(a, "prime", cached)
        dispatch(a, "prime", cached, column_major=True)
        capture("A-idle")
        dispatch(b, "A-alive")
        capture("B-probed")
        a.quit()
        capture("A-exited")
        dispatch(b, "after-release")
        b.quit()
        trace["orderly_exits"] = dict(A=a.process.returncode, B=b.process.returncode)
        save(directory / "observations.json", trace)


def experiment(args):
    from host_lock import local_experiment
    from trial_sampler import measure

    script = Path(__file__).resolve()
    sdk = args.corrected / "fixed/build/Release/bin"
    with local_experiment():
        args.root.mkdir(parents=True, exist_ok=False)
        runtime = {
            name: digest(sdk / name)
            for name in (
                "test-server.exe",
                "render-test-tool.dll",
                "slang-compiler.dll",
                "dawn.dll",
                "slang-glslang.dll",
                "dxil.dll",
                "dxcompiler.dll",
            )
        }
        pins = read(args.corrected / "Release/binaries.json")["build"]
        if any(runtime[n] != pins[n] for n in ("test-server.exe", "slang-compiler.dll")):
            raise ValueError("Unexpected worker or compiler")
        if runtime["render-test-tool.dll"] != digest(
            args.corrected / "fixed/stock/Release/bin/render-test-tool.dll"
        ):
            raise ValueError("Different render-test modules in stock and corrected Release")
        for path, dest in ((SHADER, "simple.slang"), (SHADER + ".expected.txt", "expected.txt")):
            data = subprocess.check_output(
                ["git", "-C", str(args.source), "show", f"{BASE}:{path}"]
            )
            (args.root / dest).write_bytes(data)
        save(
            args.root / "protocol.json",
            dict(
                source=BASE,
                shader=SHADER,
                runtime=runtime,
                order=ORDER,
                apis=APIS,
                expected=(args.root / "expected.txt").read_text().splitlines(),
                shader_sha256=digest(args.root / "simple.slang"),
                script_sha256=digest(script),
                adapter=args.adapter,
            ),
        )
        env = {
            k: v
            for k, v in os.environ.items()
            if not k.startswith(("SLANG_TEST_SERVER_", "SLANG_CPP_", "SLANG_FAULT_"))
        }
        for name in ("SLANG_RECORD_LAYER", "SLANG_RECORD_PATH", "VK_INSTANCE_LAYERS"):
            env.pop(name, None)
        env["PATH"] = str(sdk) + os.pathsep + env["PATH"]
        results = []
        for i, cache in enumerate(ORDER, 1):
            name = f"round-{i}-{cache}"
            directory = args.root / name
            directory.mkdir()
            cmd = [
                sys.executable,
                "-B",
                str(script),
                str(args.root),
                str(args.corrected),
                str(args.source),
                str(args.harness),
                "--adapter",
                args.adapter,
                "--round",
                name,
            ]
            rc = measure(
                directory, directory / "job", cmd, deadline_s=240, samples_enabled=False, env=env
            )
            job = read(directory / "job.json")
            if (
                rc
                or job["remaining_after_cleanup"]
                or job["surviving_descendants"]
                or job.get("supervisor_intervention")
            ):
                raise RuntimeError(f"Invalid round {name}. Inspect {directory / 'job.log'}")
            result = read(directory / "observations.json")
            if len(result["renders"]) != 20 or result["orderly_exits"] != {"A": 0, "B": 0}:
                raise ValueError(f"Incomplete worker results in {name}")
            results.append(
                dict(
                    round=name,
                    failed=[
                        (r["role"], r["phase"], r["api"])
                        for r in result["renders"]
                        if not r["passed"]
                    ],
                    job=job,
                )
            )
            save(args.root / "summary.json", results)
            print(name, "failures", results[-1]["failed"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "corrected", "source", "harness"):
        parser.add_argument(name, type=lambda s: Path(s).resolve())
    parser.add_argument("--adapter", default="RTX 4090")
    parser.add_argument(
        "--round", choices=[f"round-{n}-{cache}" for n, cache in enumerate(ORDER, 1)]
    )
    args = parser.parse_args()
    sys.path.append(str(args.harness))
    if args.round:
        run_round(args)
    else:
        experiment(args)
