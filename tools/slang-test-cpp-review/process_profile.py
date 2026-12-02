"""Supplement one measured arm with per-PID CPU from the existing scheduler snapshots."""
import argparse
import ctypes
from ctypes import wintypes
import json
from pathlib import Path
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__, add_help=False)
    parser.add_argument("--harness", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    options, _ = parser.parse_known_args()
    sys.path.append(str(options.harness.resolve()))
    import windows_activity
    import measure

    original = windows_activity.Activity
    rows = {}
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.restype = wintypes.HANDLE

    class ProcessActivity(original):
        def sample(self, members, root, sti=False):
            result = super().sample(members, root, sti)
            for identity, cpu in self.last_cpu.items():
                pid, created = identity
                if identity not in rows:
                    name = None
                    handle = kernel.OpenProcess(0x1000, False, pid)
                    if handle:
                        try:
                            image = ctypes.create_unicode_buffer(32768)
                            length = wintypes.DWORD(len(image))
                            if kernel.QueryFullProcessImageNameW(wintypes.HANDLE(handle), 0, image, ctypes.byref(length)):
                                name = Path(image.value).name
                        finally:
                            kernel.CloseHandle(wintypes.HANDLE(handle))
                    rows[identity] = dict(pid=pid, created_windows_ticks=created, image=name, coordinator=pid == root)
                rows[identity]["last_observed_cpu_s"] = cpu / 10_000_000
            return result

    windows_activity.Activity = ProcessActivity
    measure.main()
    job = json.loads((options.out / "run.json").read_text())
    observed = sum(row["last_observed_cpu_s"] for row in rows.values())
    tree = job["tree_kernel_cpu_s"] + job["tree_user_cpu_s"]
    (options.out / "process-cpu.json").write_text(json.dumps(dict(processes=list(rows.values()),
        last_observed_sum_s=observed, job_tree_s=tree, unsampled_cpu_s=tree-observed), indent=2))


if __name__ == "__main__":
    main()
