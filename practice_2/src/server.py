"""HTTP API варианта 13: XML, SQLite и фоновые задания."""

import argparse
import json
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit
from xml.etree.ElementTree import ParseError

from practice_2.src import xml_data
from practice_2.src.jobs import TaskRunner
from practice_2.src.model import FileStore, Model
from practice_2.src.sqlite_store import SQLiteStore


ROOT = Path(__file__).resolve().parents[1]
HOST = "127.0.0.1"
PORT = 8052
PREFIX = "/rest/api/v2.1/"
EVENT_PREFIX = PREFIX + "command-events/"
EVENT_INTERVAL = 0.2
EVENT_TIMEOUT = 300
ROUTES = {
    "add-agent": ("PUT", True, "agent_add"),
    "prune-agent": ("POST", False, "agent_prune"),
    "dump-agent": ("POST", False, "agent_dump"),
    "revise-agent": ("PUT", True, "agent_revise"),
    "add-command": ("PUT", True, "command_add"),
    "prune-command": ("POST", False, "command_prune"),
    "dump-command": ("POST", True, "command_dump"),
    "revise-command": ("PUT", True, "command_revise"),
    "dump-result": ("POST", True, "result_dump"),
    "dump-report": ("POST", False, "report_dump"),
}


class Application:
    """Десять обработчиков; параметры соответствуют таблице 13."""

    def __init__(self, model: Model, test_mode: bool, queue_only=False):
        self.model = model
        self.test_mode = test_mode
        self.runner = None
        if not queue_only:
            self.runner = TaskRunner(model, ROOT / "data/audio", test_mode)

    def agent_add(self, key: int, query: dict, body: dict):
        return self.model.add("agent", key, body)

    def agent_prune(self, key, query: dict, body: dict):
        if set(query) != {"key"}:
            raise ValueError("Only the key query parameter is required")
        return self.model.prune("agent", int(query["key"]))

    def agent_dump(self, key, query: dict, body: dict):
        return self.model.find("agent", query)

    def agent_revise(self, key: int, query: dict, body: dict):
        return self.model.revise("agent", key, query)

    def command_add(self, key: int, query: dict, body: dict):
        fields = dict(body)
        fields["processing"] = 1
        row = self.model.add("command", key, fields)
        if self.runner is None:
            print("Queued command", key, flush=True)
            return row
        self.runner.submit(row)
        return self.model.get("command", key)

    def command_prune(self, key, query: dict, body: dict):
        if set(query) != {"key"}:
            raise ValueError("Only the key query parameter is required")
        return self.model.prune("command", int(query["key"]))

    def command_dump(self, key: int, query: dict, body: dict):
        return self.model.find("command", dict(query, agent=key))

    def command_revise(self, key: int, query: dict, body: dict):
        if "processing" in query:
            raise ValueError("The server controls the processing field")
        if self.model.get("command", key)["processing"]:
            raise ValueError("The command is still running")
        return self.model.revise("command", key, query)

    def result_dump(self, key: int, query: dict, body: dict):
        return self.model.find("result", dict(query, command=key))

    def report_dump(self, key, query: dict, body: dict):
        if query:
            raise ValueError("The report has no query parameters")
        return self.model.report()


class ApiHandler(BaseHTTPRequestHandler):
    """Стандартные имена do_POST и do_PUT связаны с общим обработчиком."""

    def check_headers(self):
        """Вернуть код первого неподходящего заголовка в порядке задания."""
        if self.command in ("POST", "PUT", "PATCH"):
            if self.headers.get("Content-Type") != "application/xml":
                return HTTPStatus.UNSUPPORTED_MEDIA_TYPE
        for name, value in (("Accept", "application/xml"),
                            ("Accept-Language", "en")):
            if self.headers.get(name) != value:
                return HTTPStatus.NOT_ACCEPTABLE
        return None

    def dispatch(self):
        url = urlsplit(self.path)
        if not url.path.startswith(PREFIX):
            raise LookupError("Unknown route")
        name, separator, path_key = url.path[len(PREFIX):].partition("/")
        if name not in ROUTES:
            raise LookupError("Unknown route")
        method, has_key, handler_name = ROUTES[name]
        if self.command != method:
            raise PermissionError("Wrong HTTP method")
        if bool(separator) != has_key:
            raise ValueError("Unexpected or missing path parameter")
        key = None
        if has_key:
            key = int(path_key)
        query = dict(parse_qsl(url.query, keep_blank_values=True))
        body = {}
        if name in ("add-agent", "add-command"):
            size = int(self.headers.get("Content-Length", "0"))
            body = xml_data.decode(self.rfile.read(size))
            if not isinstance(body, dict):
                raise ValueError("The XML body must contain record fields")
        handler = getattr(self.server.app, handler_name)
        return handler(key, query, body)

    def send_xml(self, status: HTTPStatus, value: dict) -> None:
        body = xml_data.encode(value)
        self.send_response(status)
        self.send_header("Content-Type", "application/xml; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def handle_request(self) -> None:
        status = self.check_headers()
        if status is not None:
            self.send_xml(status, {"ok": False, "error": status.phrase})
            return
        try:
            data = self.dispatch()
            self.send_xml(HTTPStatus.OK, {"ok": True, "data": data})
        except LookupError as error:
            self.send_xml(HTTPStatus.NOT_FOUND, {
                "ok": False, "error": str(error),
            })
        except PermissionError as error:
            self.send_xml(HTTPStatus.METHOD_NOT_ALLOWED, {
                "ok": False, "error": str(error),
            })
        except (ValueError, TypeError, ParseError) as error:
            self.send_xml(HTTPStatus.BAD_REQUEST, {
                "ok": False, "error": str(error),
            })

    do_POST = handle_request
    do_PUT = handle_request
    do_PATCH = handle_request

    def do_GET(self) -> None:
        if self.path.startswith(EVENT_PREFIX):
            self.serve_events()
            return
        self.handle_request()

    def serve_events(self) -> None:
        headers = self.headers
        if (headers.get("Accept") != "text/event-stream"
                or headers.get("Accept-Language") != "en"):
            status = HTTPStatus.NOT_ACCEPTABLE
            self.send_xml(status, {"ok": False, "error": status.phrase})
            return
        try:
            key = int(self.path[len(EVENT_PREFIX):])
            self.server.app.model.get("command", key)
        except ValueError as error:
            self.send_xml(HTTPStatus.BAD_REQUEST, {
                "ok": False, "error": str(error),
            })
            return
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        try:
            self.write_events(key)
        except (BrokenPipeError, ConnectionResetError):
            return

    def write_events(self, key: int) -> None:
        model = self.server.app.model
        deadline = time.monotonic() + EVENT_TIMEOUT
        while time.monotonic() < deadline:
            results = model.find("result", {"command": key})
            if results:
                self.send_event(results[-1])
                return
            self.send_event({"state": "pending"})
            time.sleep(EVENT_INTERVAL)
        self.send_event({"state": "timeout"})

    def send_event(self, data: dict) -> None:
        body = "data: " + json.dumps(data, ensure_ascii=False) + "\n\n"
        self.wfile.write(body.encode("utf-8"))
        self.wfile.flush()
    do_DELETE = handle_request
    do_HEAD = handle_request
    do_OPTIONS = handle_request

    def log_message(self, format_string, *args) -> None:
        """Тестовый режим отключает только журнал HTTP-запросов."""
        if not self.server.app.test_mode:
            super().log_message(format_string, *args)


class ApiServer(ThreadingHTTPServer):
    def __init__(
        self, address: tuple, model: Model, test_mode=False, queue_only=False,
    ):
        super().__init__(address, ApiHandler)
        self.app = Application(model, test_mode, queue_only)

    def server_close(self) -> None:
        if self.app.runner is not None:
            self.app.runner.close()
        self.app.model.store.close()
        super().server_close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default=HOST)
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--database", type=Path)
    parser.add_argument(
        "--backend", choices=("sqlite", "files"), default="sqlite",
    )
    parser.add_argument("--test-mode", action="store_true")
    parser.add_argument("--queue-only", action="store_true")
    arguments = parser.parse_args()
    if arguments.queue_only and arguments.backend != "sqlite":
        parser.error("--queue-only requires SQLite")
    database = arguments.database
    if database is None:
        database = ROOT / "data" / arguments.backend / "api.db"
    store_type = FileStore
    if arguments.backend == "sqlite":
        store_type = SQLiteStore
    model = Model(store_type(database))
    server = ApiServer(
        (arguments.host, arguments.port), model, arguments.test_mode,
        arguments.queue_only,
    )
    print("HTTP API", server.server_address, flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Server stopped")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
