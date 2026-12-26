"""Starts the process that opens documents, and stops it in time. Used by the service in the container and by the application without one."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
from pathlib import Path

CODE = Path(__file__).resolve().parents[2]
PASSED_ON = ("PATH", "TESSDATA_PREFIX", "SYSTEMROOT", "LD_LIBRARY_PATH")


def run(folder: Path, language: str, max_pages: int, seconds: int) -> str:
    """Reads FOLDER/in; writes FOLDER/out and FOLDER/result.json. Returns "ok", "crashed" or "timeout"."""
    command = [sys.executable, "-m", "app.reader", str(folder), language, str(max_pages), str(seconds)]
    env = {k: os.environ[k] for k in PASSED_ON if k in os.environ}  # nothing else: no key, no paths
    with (folder / "result.json").open("wb") as output:  # a file, not a pipe: its size is limited in the reader
        process = subprocess.Popen(command, cwd=CODE, env={**env, "OMP_THREAD_LIMIT": "1"}, stdin=subprocess.DEVNULL,
                                   stdout=output, stderr=subprocess.DEVNULL, start_new_session=True)
        try:
            process.communicate(timeout=seconds)
        except subprocess.TimeoutExpired:
            if hasattr(os, "killpg"):
                os.killpg(process.pid, signal.SIGKILL)  # Tesseract as well
            process.kill()
            process.communicate()
            return "timeout"
    return "ok" if process.returncode == 0 else "crashed"
