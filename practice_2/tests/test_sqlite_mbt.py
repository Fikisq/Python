"""Те же сценарии HTTP API после замены файловой базы на SQLite."""

import unittest
from pathlib import Path

from practice_2.src.sqlite_store import SQLiteStore
from practice_2.tests.test_http_mbt import HttpMachine


class SQLiteMachine(HttpMachine):
    def make_store(self, path: Path):
        return SQLiteStore(path)


class TestSQLiteApi(SQLiteMachine.TestCase):
    pass


if __name__ == "__main__":
    unittest.main(verbosity=2)
