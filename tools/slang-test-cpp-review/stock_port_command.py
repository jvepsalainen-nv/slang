"""Translate review-only fault switches for the opt-in scheduler inside stock slang-test."""

import os


def stock_command(command, env=None):
    argv = [command[0], "-dependency-safe-schedule"]
    env = dict(os.environ if env is None else env)
    remaining = iter(command[1:])
    options = {
        "--cpp-events": "SLANG_CPP_EVENTS",
        "--cpp-worker": "SLANG_CPP_WORKER",
        "--cpp-worker-script": "SLANG_CPP_WORKER_SCRIPT",
        "--cpp-cancel-file": "SLANG_CPP_CANCEL_FILE",
    }
    for arg in remaining:
        if arg in options:
            env[options[arg]] = next(remaining)
        else:
            argv.append(arg)
    return argv, env
