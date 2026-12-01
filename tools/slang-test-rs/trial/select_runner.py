"""Pass a production-style invocation to the selected runner using the existing fixture cwd."""
import os
from pathlib import Path
import subprocess
import sys


def command(args, env):
    native_dir = env.get("SLANG_TEST_BIN")
    if not native_dir:
        raise ValueError("Set SLANG_TEST_BIN to the native distribution's bin directory")
    native_dir = Path(native_dir).resolve()
    runner = env.get("SLANG_TEST_RUNNER", "cpp")
    if runner == "cpp":
        exe = native_dir / ("slang-test.exe" if os.name == "nt" else "slang-test")
        return [str(exe), *args]
    if runner == "rust":
        exe = env.get("SLANG_TEST_RUST_EXE")
        if not exe:
            raise ValueError("Set SLANG_TEST_RUST_EXE to the Rust trial executable")
        return [str(Path(exe).resolve()), "--bin-dir", str(native_dir), *args]
    raise ValueError(f"Unknown SLANG_TEST_RUNNER {runner!r}. Choose cpp or rust.")


if __name__ == "__main__":
    try:
        argv = command(sys.argv[1:], os.environ)
        if os.name != "nt":
            os.execv(argv[0], argv)
        sys.exit(subprocess.call(argv))
    except (OSError, ValueError) as error:
        sys.exit(str(error))
