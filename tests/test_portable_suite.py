"""Guards the macOS port: the portable tests must not secretly need Windows.

Runs the rest of the suite in a fresh process with tests/emulate_non_windows.py
(Windows libraries blocked, smartclip.osapi set to "macOS"). Tests that need
the real Windows APIs are marked `windows_only` and are skipped there. A new
test that imports win32 without that marker fails here, on Windows, before it
can break a Mac. This is an emulation, not a run on a real Mac.
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

TESTS = Path(__file__).parent


@pytest.mark.windows_only  # skipped inside the emulated run, so it cannot recurse
def test_portable_tests_pass_without_windows() -> None:
    env = {
        **os.environ,
        "QT_QPA_PLATFORM": "offscreen",
        "PYTHONPATH": os.pathsep.join([str(TESTS), os.environ.get("PYTHONPATH", "")]),
    }
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "emulate_non_windows", "-x",
         "--no-header", str(TESTS)],
        capture_output=True, text=True, env=env, timeout=600, cwd=TESTS.parent,
    )
    tail = "\n".join(result.stdout.splitlines()[-25:])
    assert result.returncode == 0, tail
    assert " passed" in result.stdout, tail
