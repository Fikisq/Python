"""Выполнение CLI в фоне; тестовый режим не запускает FFmpeg."""

import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


CLI = Path(__file__).with_name("cli.py")
WORKERS = 2
TIMEOUT = 130


def convert_command(command: dict, folder: Path) -> dict:
    started = time.monotonic()
    output = folder / (str(command["key"]) + ".ogg")
    values = {"output": "", "state": "error", "failure": ""}
    try:
        completed = subprocess.run(
            [sys.executable, str(CLI), command["argument"], str(output)],
            stdin=subprocess.DEVNULL, capture_output=True,
            text=True, encoding="utf-8",
            env=dict(os.environ, PYTHONIOENCODING="utf-8"),
            timeout=TIMEOUT,
        )
        if completed.returncode:
            values["failure"] = completed.stderr.strip()
        else:
            values["output"] = str(output.resolve())
            values["state"] = "done"
    except (OSError, subprocess.TimeoutExpired) as error:
        values["failure"] = str(error)
    values["cache_hit"] = 0
    values["duration"] = int((time.monotonic() - started) * 1000)
    return values


class TaskRunner:
    def __init__(self, model, folder: Path, test_mode: bool) -> None:
        self.model = model
        self.folder = folder
        self.test_mode = test_mode
        self.pool = ThreadPoolExecutor(max_workers=WORKERS)

    def submit(self, command: dict) -> None:
        """В тестовом режиме вернуть предсказуемый результат без subprocess."""
        if self.test_mode:
            self.model.finish(command["key"], {
                "output": "test.ogg", "state": "done", "failure": "",
                "cache_hit": 0, "duration": 0,
            })
        else:
            self.pool.submit(self.execute, command)

    def execute(self, command: dict) -> None:
        values = convert_command(command, self.folder)
        self.model.finish(command["key"], values)

    def close(self) -> None:
        self.pool.shutdown(wait=True)
