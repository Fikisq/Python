"""Интеграционные проверки очереди, исполнителя и SSE."""

import asyncio
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http import HTTPStatus
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch

from practice_2.src import cli, examples, jobs, server, worker
from practice_2.src.client import ApiClient, ApiError, HEADERS
from practice_2.src.examples import generate_example
from practice_2.src.server import ApiServer, Model, ROOT, SQLiteStore


WORKER_ENTRY = """
import _thread
import os
import runpy
import threading


def wait_for_stop():
    os.read(0, 1)
    _thread.interrupt_main()


threading.Thread(target=wait_for_stop, daemon=True).start()
runpy.run_module("practice_2.src.worker", run_name="__main__")
"""


class AsyncApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name)
        self.database = self.folder / "api.db"
        model = Model(SQLiteStore(self.database))
        self.server = ApiServer(
            ("127.0.0.1", 0), model, test_mode=True, queue_only=True,
        )
        thread = threading.Thread(target=self.server.serve_forever)
        thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(self.server.shutdown)
        self.client = ApiClient(port=self.server.server_port)
        self.client.agent_add(1, 1)

    def fields(self, path):
        return dict(
            timestamp=1, agent=1, argument=str(path),
            description="audio", tags="demo", processing=0,
        )

    def start_worker(self):
        process = subprocess.Popen([
            sys.executable, "-c", WORKER_ENTRY, "0.05",
            "--database", str(self.database), "--audio", str(self.folder),
        ], stdin=subprocess.PIPE)
        self.addCleanup(self.stop_worker, process)
        return process

    def stop_worker(self, process):
        process.stdin.close()
        try:
            self.assertEqual(process.wait(timeout=5), 0)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=5)

    async def wait_pending(self, keys):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            rows = self.client.command_dump(1, processing=1)
            if {row["key"] for row in rows} == keys:
                return
            await asyncio.sleep(0.02)
        self.fail("The tasks were not persisted")

    async def test_two_audio_files(self):
        cases = json.loads((ROOT / "examples/cases.json").read_text())
        tasks = []
        for key, case in enumerate(cases[:2], start=1):
            path = await asyncio.to_thread(generate_example, case, self.folder)
            task = asyncio.create_task(
                self.client.command_run(key, **self.fields(path)),
            )
            tasks.append(task)
        await self.wait_pending({1, 2})
        self.assertEqual(self.client.result_dump(1), [])
        self.assertEqual(self.client.result_dump(2), [])
        self.assertFalse(any(task.done() for task in tasks))
        self.start_worker()
        results = await asyncio.wait_for(asyncio.gather(*tasks), 15)
        for key, result in enumerate(results, start=1):
            self.assertEqual(result["state"], "done")
            self.assertEqual(result["command"], key)
            audio = Path(result["output"])
            self.assertEqual(audio.read_bytes()[:4], b"OggS")
            self.assertEqual(self.client.result_dump(key), [result])
        self.assertEqual(len(self.client.command_dump(1, processing=0)), 2)

    async def test_failure_and_duplicate(self):
        self.start_worker()
        fields = self.fields(self.folder / "missing.webm")
        result = await asyncio.wait_for(
            self.client.command_run(1, **fields), 10,
        )
        self.assertEqual(result["state"], "error")
        self.assertTrue(result["failure"])
        with self.assertRaises(ApiError):
            await self.client.command_run(1, **fields)

    async def test_unknown_event_command(self):
        with self.assertRaises(ApiError):
            await asyncio.to_thread(self.client.wait_result, 999)

    async def test_event_headers_and_timeout(self):
        status, _ = self.client.request("GET", "command-events/1")
        self.assertEqual(status, HTTPStatus.NOT_ACCEPTABLE)
        with patch("practice_2.src.server.EVENT_TIMEOUT", 0):
            with self.assertRaises(TimeoutError):
                await self.client.command_run(1, **self.fields("a.webm"))
        with patch("practice_2.src.server.ApiHandler.write_events"):
            with self.assertRaises(ConnectionError):
                await asyncio.to_thread(self.client.wait_result, 1)

    async def test_older_timestamp_still_runs(self):
        self.start_worker()
        fields = self.fields(self.folder / "missing.webm")
        for key in (1, 2):
            result = await asyncio.wait_for(
                self.client.command_run(key, **fields), 10,
            )
            self.assertEqual(result["state"], "error")

    async def test_invalid_xml_record(self):
        status, _ = self.client.request("PUT", "add-agent/1", body=[])
        self.assertEqual(status, HTTPStatus.BAD_REQUEST)

    async def test_http_prefix_and_head(self):
        connection = HTTPConnection("127.0.0.1", self.server.server_port)
        try:
            connection.request("GET", "/outside", headers=HEADERS)
            response = connection.getresponse()
            self.assertEqual(response.status, HTTPStatus.NOT_FOUND)
            response.read()
            connection.request("HEAD", "/outside", headers=HEADERS)
            response = connection.getresponse()
            self.assertEqual(response.status, HTTPStatus.NOT_FOUND)
            self.assertEqual(response.read(), b"")
        finally:
            connection.close()

    async def test_report_deduplicates_pending_commands(self):
        fields = self.fields("a.webm")
        fields["timestamp"] = int(time.time())
        for key in (1, 2):
            self.client.command_add(key, **fields)
        self.assertEqual(self.client.report_dump(), [
            {"tags": "demo", "cache_hit": None},
        ])
        with self.assertRaises(ApiError):
            self.client.command_dump(1, processing=2)

    async def test_client_handles_closed_event_connection(self):
        self.client.command_add(1, **self.fields("a.webm"))
        with patch.object(
            server.ApiHandler, "write_events", side_effect=BrokenPipeError,
        ):
            with self.assertRaises(ConnectionError):
                await asyncio.to_thread(self.client.wait_result, 1)

    async def test_demo_reports_conversion_failure(self):
        self.start_worker()
        source = self.folder / "missing.webm"
        with patch.object(examples, "generate_example", return_value=source):
            with self.assertRaises(RuntimeError):
                await examples.demonstrate_api([{}], self.server.server_port)

    async def test_demo_uses_sse(self):
        self.start_worker()
        example_dir = self.folder / "examples"
        example_dir.mkdir()
        cases = (ROOT / "examples/cases.json").read_bytes()
        (example_dir / "cases.json").write_bytes(cases)
        port = str(self.server.server_port)
        args = ["examples", "--async-api", "--port", port]
        with patch.object(examples, "ROOT", self.folder):
            with patch.object(sys, "argv", args):
                for _ in range(2):
                    await asyncio.wait_for(
                        asyncio.to_thread(examples.main), 15,
                    )
        commands = SQLiteStore(self.database).all("command")
        self.assertEqual(len(commands), 4)
        self.assertEqual({row["processing"] for row in commands}, {0})


class EntrypointTests(unittest.TestCase):
    def test_worker_rejects_nonpositive_interval(self):
        with self.assertRaises(SystemExit) as error:
            with patch.object(sys, "argv", ["worker", "0"]):
                worker.main()
        self.assertEqual(error.exception.code, 2)

    def test_server_rejects_file_queue(self):
        args = ["server", "--backend", "files", "--queue-only"]
        with self.assertRaises(SystemExit) as error:
            with patch.object(sys, "argv", args):
                server.main()
        self.assertEqual(error.exception.code, 2)

    def test_cli_reports_missing_input(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "missing.webm"
            output = source.with_suffix(".ogg")
            args = ["cli", str(source), str(output)]
            with self.assertRaises(SystemExit) as error:
                with patch.object(sys, "argv", args):
                    cli.main()
            self.assertEqual(error.exception.code, 1)

    def test_ffmpeg_lookup_and_missing_installation(self):
        with tempfile.TemporaryDirectory() as folder:
            local = Path(folder) / "Programs/ffmpeg/current/bin"
            local.mkdir(parents=True)
            with patch.dict(os.environ, {"LOCALAPPDATA": folder}):
                with patch.object(cli.shutil, "which", return_value=None):
                    with self.assertRaises(FileNotFoundError):
                        cli.find_ffmpeg()
                    executable = local / "ffmpeg.exe"
                    executable.touch()
                    self.assertEqual(cli.find_ffmpeg(), str(executable))

    def test_corrupt_webm_reports_ffmpeg_error(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "corrupt.webm"
            source.write_bytes(b"invalid WebM")
            with self.assertRaises(ValueError):
                cli.extract_audio(source, source.with_suffix(".ogg"))

    def test_local_example_and_cli_entrypoint(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            example_dir = folder / "examples"
            example_dir.mkdir()
            cases = json.loads((ROOT / "examples/cases.json").read_text())
            (example_dir / "cases.json").write_text(json.dumps(cases[:1]))
            with patch.object(examples, "ROOT", folder):
                with patch.object(sys, "argv", ["examples"]):
                    examples.main()
            source = folder / "data/examples" / (cases[0]["name"] + ".webm")
            output = folder / "converted.ogg"
            result = subprocess.run([
                sys.executable, "-m", "practice_2.src.cli",
                str(source), str(output),
            ], capture_output=True, timeout=15, check=True)
            self.assertTrue(result.stdout)
            self.assertEqual(output.read_bytes()[:4], b"OggS")

    def test_job_recovers_from_unavailable_process(self):
        with tempfile.TemporaryDirectory() as folder:
            command = {"key": 1, "argument": "a.webm"}
            with patch.object(jobs.subprocess, "run", side_effect=OSError):
                values = jobs.convert_command(command, Path(folder))
        self.assertEqual(values["state"], "error")

    def test_server_entrypoints(self):
        with tempfile.TemporaryDirectory() as folder:
            explicit = Path(folder) / "explicit.db"
            modes = [[], ["--backend", "files"], ["--database", str(explicit)]]
            for mode in modes:
                args = ["server", "--port", "0", *mode]
                with patch.object(server, "ROOT", Path(folder)):
                    with patch.object(sys, "argv", args):
                        self.check_server_start()

    def check_server_start(self):
        with patch.object(
            server.ApiServer, "serve_forever", side_effect=KeyboardInterrupt,
        ):
            server.main()

    def test_server_module_passes_explicit_arguments(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "api.db"
            result = subprocess.run([
                sys.executable, "-m", "practice_2.src.server",
                "--database", str(path), "--backend", "files", "--queue-only",
            ], capture_output=True, timeout=15)
            self.assertEqual(result.returncode, 2)

    def test_examples_module_passes_async_arguments(self):
        with socket.socket() as reserved:
            reserved.bind(("127.0.0.1", 0))
            port = str(reserved.getsockname()[1])
            result = subprocess.run([
                sys.executable, "-m", "practice_2.src.examples",
                "--async-api", "--port", port,
            ], capture_output=True, timeout=15)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b"ConnectionRefusedError", result.stderr)
