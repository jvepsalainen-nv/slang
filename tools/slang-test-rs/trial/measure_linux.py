"""Measure one command in a fresh cgroup v2. A privileged supervisor can drop to the trial user's UID."""
import argparse
import json
import os
from pathlib import Path
import pwd
import time
import uuid

def measure(args):
    cg = args.cgroup_parent / ("slang-trial-" + uuid.uuid4().hex)
    user = pwd.getpwnam(args.user) if args.user else None
    if not args.command:
        raise ValueError("specify a command")
    cg.mkdir()
    try:
        if not (cg / "memory.peak").exists():
            raise RuntimeError(f"memory controller missing in {cg}")
        env = os.environ.copy()
        log = args.result.with_suffix(".log")
        with log.open("xb") as output:
            start = time.monotonic()
            pid = os.fork()
            if pid == 0:
                try:
                    (cg / "cgroup.procs").write_text(str(os.getpid()))
                    if user:
                        os.initgroups(user.pw_name, user.pw_gid)
                        os.setgid(user.pw_gid)
                        os.setuid(user.pw_uid)
                        env.update(HOME=user.pw_dir, USER=user.pw_name, LOGNAME=user.pw_name)
                    os.chdir(args.cwd)
                    os.dup2(output.fileno(), 1)
                    os.dup2(output.fileno(), 2)
                    os.execvpe(args.command[0], args.command, env)
                except BaseException as e:
                    os.write(output.fileno(), str(e).encode())
                    os._exit(127)
            _, status = os.waitpid(pid, 0)
            parent_wall = time.monotonic()-start
            deadline=time.monotonic()+15
            def members():
                return (cg/"cgroup.procs").read_text().split()
            while members() and time.monotonic()<deadline:
                time.sleep(.05)
            remaining=members()
            record=dict(command=args.command, exit_code=os.waitstatus_to_exitcode(status),
                        wall_s=time.monotonic()-start, parent_wall_s=parent_wall,
                        memory_peak_bytes=int((cg/"memory.peak").read_text()),
                        cgroup_memory_stat=(cg/"memory.stat").read_text(),
                        surviving_descendants=remaining, metric="cgroup v2 memory.peak includes charged page cache")
            verified_empty=record["wall_s"]
            remaining_after=remaining
            if remaining:
                (cg/"cgroup.kill").write_text("1")
                deadline=time.monotonic()+5
                while members() and time.monotonic()<deadline:
                    time.sleep(.01)
                remaining_after=members()
                verified_empty=None if remaining_after else time.monotonic()-start
            record["remaining_after_cleanup"]=len(remaining_after)
            record["verified_tree_empty_s"]=verified_empty
            args.result.with_suffix(".json").write_text(json.dumps(record,indent=2))
            return record["exit_code"] or int(bool(remaining))
    finally:
        if (cg/"cgroup.procs").read_text().strip():
            (cg/"cgroup.kill").write_text("1")
            deadline=time.monotonic()+5
            while (cg/"cgroup.procs").read_text().strip() and time.monotonic()<deadline:
                time.sleep(.05)
        cg.rmdir()

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--cgroup-parent",type=Path,default=Path("/sys/fs/cgroup"))
    p.add_argument("--user")
    p.add_argument("cwd",type=Path)
    p.add_argument("result",type=Path)
    p.add_argument("command",nargs=argparse.REMAINDER)
    raise SystemExit(measure(p.parse_args()))
