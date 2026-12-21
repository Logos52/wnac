#!/usr/bin/env python3
"""One command for the WNAC gate: comments, syntax, and the unittest suite.

The process exits non-zero when a step fails or when any test is skipped.
"""
import os
import subprocess
import sys
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def gate_status(result):
    skipped = len(result.skipped)
    if result.testsRun == 0 or skipped > 0 or not result.wasSuccessful():
        return 1
    return 0


def run_suite():
    if ROOT not in sys.path:
        sys.path.insert(0, ROOT)
    suite = unittest.defaultTestLoader.discover(
        os.path.join(ROOT, "tests"), pattern="test_*.py", top_level_dir=ROOT)
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    skipped = len(result.skipped)
    sys.stdout.write(
        f"unittest: ran {result.testsRun} skipped {skipped} "
        f"failures {len(result.failures)} errors {len(result.errors)}\n"
    )
    return gate_status(result)


def main():
    started = time.perf_counter()
    os.chdir(ROOT)
    check = subprocess.run(
        [sys.executable, os.path.join(ROOT, "scripts", "check_no_comments.py")],
        cwd=ROOT,
    )
    if check.returncode != 0:
        return check.returncode
    status = run_suite()
    elapsed = time.perf_counter() - started
    label = "ok" if status == 0 else "failed"
    sys.stdout.write(f"verify: {label} in {elapsed:.3f}s\n")
    return status


if __name__ == "__main__":
    sys.exit(main())
