"""Таблицы варианта 13, проверки связей и файловая база shelve."""

import dbm.dumb
import shelve
import threading
import time
from pathlib import Path


SCHEMA = {
    "agent": {"key": int, "timestamp": int},
    "command": {
        "key": int, "timestamp": int, "argument": str, "agent": int,
        "description": str, "tags": str, "processing": int,
    },
    "result": {
        "key": int, "timestamp": int, "output": str, "state": str,
        "failure": str, "command": int, "cache_hit": int, "duration": int,
    },
}
SIX_MINUTES = 6 * 60
FLAGS = (0, 1)


def convert_fields(table: str, fields: dict) -> dict:
    """Проверить имена полей и привести числа из XML или query string."""
    converted = {}
    for name, value in fields.items():
        if name not in SCHEMA[table]:
            raise ValueError("Unknown field " + name)
        converted[name] = SCHEMA[table][name](value)
    for name in ("processing", "cache_hit"):
        if name in converted and converted[name] not in FLAGS:
            raise ValueError(name + " must be 0 or 1")
    return converted


class FileStore:
    """Файловая СУБД: shelve поверх dbm.dumb, без SQLite."""

    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = str(path)

    def open(self):
        return shelve.Shelf(dbm.dumb.open(self.path, "c"))

    def all(self, table: str) -> list[dict]:
        with self.open() as database:
            rows = database.get(table, {})
        return sorted(rows.values(), key=lambda row: row["key"])

    def put(self, table: str, row: dict) -> None:
        with self.open() as database:
            rows = database.get(table, {})
            rows[row["key"]] = dict(row)
            database[table] = rows

    def delete(self, table: str, key: int) -> None:
        with self.open() as database:
            rows = database.get(table, {})
            del rows[key]
            database[table] = rows

    def close(self) -> None:
        """Файлы закрываются после каждой операции."""


class Model:
    """Общие правила модели не зависят от способа хранения."""

    def __init__(self, store, clock=time.time) -> None:
        self.store = store
        self.clock = clock
        self.lock = threading.RLock()

    def find(self, table: str, filters: dict) -> list[dict]:
        with self.lock:
            filters = convert_fields(table, filters)
            rows = []
            for row in self.store.all(table):
                if all(row[name] == value for name, value in filters.items()):
                    rows.append(row)
            return rows

    def get(self, table: str, key: int) -> dict:
        rows = self.find(table, {"key": key})
        if not rows:
            raise ValueError("Record not found")
        return rows[0]

    def check_relation(self, table: str, row: dict) -> None:
        if table == "command":
            self.get("agent", row["agent"])
        if table == "result":
            self.get("command", row["command"])

    def add(self, table: str, key: int, fields: dict) -> dict:
        with self.lock:
            if "key" in fields:
                raise ValueError("The key belongs in the URL path")
            row = convert_fields(table, dict(fields, key=key))
            if set(row) != set(SCHEMA[table]):
                raise ValueError("All record fields are required")
            if self.find(table, {"key": key}):
                raise ValueError("The key already exists")
            self.check_relation(table, row)
            self.store.put(table, row)
            return row

    def revise(self, table: str, key: int, changes: dict) -> dict:
        with self.lock:
            if "key" in changes:
                raise ValueError("The key cannot be changed")
            row = self.get(table, key)
            row.update(convert_fields(table, changes))
            self.check_relation(table, row)
            self.store.put(table, row)
            return row

    def prune(self, table: str, key: int) -> dict:
        with self.lock:
            row = self.get(table, key)
            if table == "agent" and self.find("command", {"agent": key}):
                raise ValueError("The agent has commands")
            if table == "command":
                if row["processing"]:
                    raise ValueError("The command is still running")
                for result in self.find("result", {"command": key}):
                    self.store.delete("result", result["key"])
            self.store.delete(table, key)
            return row

    def finish(self, key: int, values: dict) -> dict:
        """Сохранить результат фоновой задачи и снять признак обработки."""
        with self.lock:
            results = self.find("result", {})
            result_key = 1
            if results:
                result_key = results[-1]["key"] + 1
            fields = dict(values, command=key, timestamp=int(self.clock()))
            result = self.add("result", result_key, fields)
            self.revise("command", key, {"processing": 0})
            return result

    def report(self) -> list[dict]:
        """Формула 13: отбор, левое соединение и проекция без дубликатов."""
        with self.lock:
            boundary = int(self.clock()) - SIX_MINUTES
            rows = []
            for command in self.find("command", {}):
                if command["timestamp"] < boundary:
                    continue
                results = self.find("result", {"command": command["key"]})
                if not results:
                    results = [{"cache_hit": None}]
                for result in results:
                    row = {
                        "tags": command["tags"],
                        "cache_hit": result["cache_hit"],
                    }
                    if row not in rows:
                        rows.append(row)
            return rows
