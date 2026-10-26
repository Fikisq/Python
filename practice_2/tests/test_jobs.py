"""Отдельные реальные проверки subprocess, не включаемые в MBT-покрытие."""

import tempfile
import threading
import time
import unittest
from pathlib import Path

from practice_2.src.client import ApiClient
from practice_2.src.examples import generate_example
from practice_2.src.model import FileStore, Model
from practice_2.src.server import ApiServer


ATTEMPTS = 200
POLL_DELAY = 0.05


def wait_result(client: ApiClient, key: int) -> dict:
    for _ in range(ATTEMPTS):
        results = client.result_dump(key)
        if results:
            return results[0]
        time.sleep(POLL_DELAY)
    raise AssertionError("The background task did not finish")


def run_job(store_type, folder: Path, source: Path) -> dict:
    server = ApiServer(("127.0.0.1", 0), Model(store_type(folder / "db")))
    server.app.runner.folder = folder / "audio"
    thread = threading.Thread(
        target=server.serve_forever,
        kwargs={"poll_interval": 0.01}, daemon=True,
    )
    thread.start()
    client = ApiClient(port=server.server_port)
    try:
        now = int(time.time())
        client.agent_add(1, now)
        client.command_add(
            10, timestamp=now, argument=str(source), agent=1,
            description="audio", tags="integration", processing=0,
        )
        result = wait_result(client, 10)
        assert client.command_dump(1)[0]["processing"] == 0
        return result
    finally:
        server.shutdown()
        thread.join()
        server.server_close()


class FileJobs(unittest.TestCase):
    def store_type(self):
        return FileStore

    def test_real_audio(self) -> None:
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            source = generate_example({
                "name": "input", "frequency": 440, "duration": 0.5,
            }, folder)
            result = run_job(self.store_type(), folder, source)
            self.assertEqual(result["state"], "done")
            output = Path(result["output"])
            self.assertTrue(output.read_bytes().startswith(b"OggS"))
            self.assertIn(b"vorbis", output.read_bytes())
            self.assertEqual(result["failure"], "")

    def test_failed_job(self) -> None:
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            source = folder / "missing.webm"
            result = run_job(self.store_type(), folder, source)
            self.assertEqual(result["state"], "error")
            self.assertTrue(result["failure"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
