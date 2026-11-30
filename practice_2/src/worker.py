"""Отдельный процесс выполнения задач из SQLite."""

import argparse
import math
import time
from pathlib import Path

from practice_2.src.jobs import convert_command
from practice_2.src.server import ROOT
from practice_2.src.sqlite_store import SQLiteStore


DEFAULT_DATABASE = ROOT / "data/sqlite/api.db"
DEFAULT_AUDIO = ROOT / "data/audio"
PENDING = 1


def run_command(store: SQLiteStore, command: dict, folder: Path) -> None:
    """Вызвать утилиту и сохранить результат вычисления."""
    key = command["key"]
    print("Started command", key, flush=True)
    values = convert_command(command, folder)
    values["timestamp"] = int(time.time())
    store.finish_pending(key, values)
    print("Saved result", key, values["state"], flush=True)


def run_worker(store: SQLiteStore, folder: Path, interval: float) -> None:
    """Последовательно выполнить снимок ожидающих задач."""
    updated = float("-inf")
    while True:
        commands = store.all("command")
        pending = [
            command for command in commands
            if command["processing"] == PENDING
        ]
        if not pending:
            time.sleep(interval)
            continue
        triggered = time.time()
        fresh = [row for row in pending if row["timestamp"] > updated]
        late = [row for row in pending if row["timestamp"] <= updated]
        for command in fresh + late:
            run_command(store, command, folder)
        updated = triggered


def positive_seconds(value: str) -> float:
    seconds = float(value)
    if not math.isfinite(seconds) or seconds <= 0:
        raise argparse.ArgumentTypeError("N must be positive and finite")
    return seconds


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("N", type=positive_seconds)
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE)
    parser.add_argument("--audio", type=Path, default=DEFAULT_AUDIO)
    arguments = parser.parse_args()
    store = SQLiteStore(arguments.database)
    print("Worker started, N =", arguments.N, flush=True)
    try:
        run_worker(store, arguments.audio, arguments.N)
    except KeyboardInterrupt:
        print("Worker stopped", flush=True)
    finally:
        store.close()


if __name__ == "__main__":
    main()
