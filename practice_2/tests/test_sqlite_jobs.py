"""Настоящее задание subprocess после подключения PonyORM."""

import unittest

from practice_2.src.sqlite_store import SQLiteStore
from practice_2.tests import test_jobs


class SQLiteJobs(test_jobs.FileJobs):
    def store_type(self):
        return SQLiteStore


if __name__ == "__main__":
    unittest.main(verbosity=2)
