"""Все десять обработчиков проверяются сценариями Hypothesis через HTTP."""

import tempfile
import threading
import unittest
from http import HTTPStatus
from pathlib import Path

from hypothesis import settings, strategies as st
from hypothesis.stateful import RuleBasedStateMachine
from hypothesis.stateful import invariant, precondition, rule

from practice_2.src.client import HEADERS, ApiClient, ApiError
from practice_2.src.model import FileStore, Model
from practice_2.src.server import ApiServer


NOW = 2000
WINDOW = 360
KEY_VALUES = tuple(range(5))
KEYS = st.sampled_from(KEY_VALUES)
TIMES = st.sampled_from([NOW - WINDOW - 1, NOW - WINDOW, NOW, NOW + 1])
TEXT = st.text(alphabet="ab <>&Я", max_size=5)


@settings(max_examples=30, stateful_step_count=25, deadline=None,
          derandomize=True)
class HttpMachine(RuleBasedStateMachine):
    def make_store(self, path: Path):
        return FileStore(path)

    def __init__(self) -> None:
        super().__init__()
        self.folder = tempfile.TemporaryDirectory()
        self.open_server()
        self.agents = {}
        self.commands = {}
        self.results = {}

    def open_server(self) -> None:
        store = self.make_store(Path(self.folder.name) / "database")
        server_model = Model(store, clock=lambda: NOW)
        self.server = ApiServer(("127.0.0.1", 0), server_model, True)
        self.thread = threading.Thread(
            target=self.server.serve_forever,
            kwargs={"poll_interval": 0.01}, daemon=True,
        )
        self.thread.start()
        self.client = ApiClient(port=self.server.server_port)

    def close_server(self) -> None:
        self.server.shutdown()
        self.thread.join()
        self.server.server_close()

    def teardown(self) -> None:
        self.close_server()
        self.folder.cleanup()

    def expect_error(self, operation: str, **arguments) -> None:
        try:
            getattr(self.client, operation)(**arguments)
        except ApiError as error:
            assert error.status == HTTPStatus.BAD_REQUEST
        else:
            raise AssertionError("The API accepted an invalid operation")

    @invariant()
    def check_state(self) -> None:
        """Сверить состояние API с независимыми словарями после шага."""
        self.agent_dump()
        for agent in self.agents:
            self.command_dump(agent)
        for command in self.commands:
            self.result_dump(command)
        self.report_dump()

    @rule(key=KEYS, timestamp=TIMES)
    def agent_add(self, key: int, timestamp: int) -> None:
        if key in self.agents:
            self.expect_error("agent_add", key=key, timestamp=timestamp)
            return
        expected = {"key": key, "timestamp": timestamp}
        assert self.client.agent_add(key, timestamp) == expected
        self.agents[key] = expected

    @rule(data=st.data())
    def agent_prune(self, data) -> None:
        keys = sorted(self.agents) or KEY_VALUES
        key = data.draw(st.sampled_from(keys), label="key")
        linked = any(row["agent"] == key for row in self.commands.values())
        if key not in self.agents or linked:
            self.expect_error("agent_prune", key=key)
            return
        assert self.client.agent_prune(key) == self.agents.pop(key)

    def agent_dump(self) -> None:
        expected = sorted(self.agents.values(), key=lambda row: row["key"])
        assert self.client.agent_dump() == expected

    @precondition(lambda self: bool(self.agents))
    @rule(data=st.data(), timestamp=TIMES)
    def agent_revise(self, data, timestamp: int) -> None:
        key = data.draw(st.sampled_from(sorted(self.agents)), label="key")
        self.agents[key]["timestamp"] = timestamp
        assert self.client.agent_revise(key, timestamp=timestamp) == (
            self.agents[key]
        )

    @precondition(lambda self: self.agents and
                  len(self.commands) < len(KEY_VALUES))
    @rule(data=st.data(), timestamp=TIMES, tags=TEXT)
    def command_add(self, data, timestamp, tags) -> None:
        free_keys = sorted(set(KEY_VALUES) - self.commands.keys())
        key = data.draw(st.sampled_from(free_keys), label="key")
        agent = data.draw(st.sampled_from(sorted(self.agents)), label="agent")
        fields = {
            "agent": agent, "timestamp": timestamp, "tags": tags,
            "argument": "sample.webm", "description": "audio", "processing": 0,
        }
        expected = dict(fields, key=key, processing=0)
        assert self.client.command_add(key, **fields) == expected
        self.commands[key] = expected
        result_key = max(self.results, default=0) + 1
        self.results[result_key] = {
            "key": result_key, "timestamp": NOW, "command": key,
            "output": "test.ogg", "state": "done", "failure": "",
            "cache_hit": 0, "duration": 0,
        }

    @rule(data=st.data())
    def command_prune(self, data) -> None:
        keys = sorted(self.commands) or KEY_VALUES
        key = data.draw(st.sampled_from(keys), label="key")
        if key not in self.commands:
            self.expect_error("command_prune", key=key)
            return
        row = self.commands[key]
        if row["processing"]:
            self.expect_error("command_prune", key=key)
            return
        assert self.client.command_prune(key) == self.commands.pop(key)
        self.results = {
            key_: row for key_, row in self.results.items()
            if row["command"] != key
        }
        assert self.client.result_dump(key) == []

    def command_dump(self, agent: int) -> None:
        expected = [
            row for key, row in sorted(self.commands.items())
            if row["agent"] == agent
        ]
        assert self.client.command_dump(agent) == expected

    def finished_commands(self) -> list[int]:
        return sorted(key for key, row in self.commands.items()
                      if not row["processing"])

    @precondition(lambda self: bool(self.finished_commands()))
    @rule(data=st.data(), tags=TEXT)
    def command_revise(self, data, tags: str) -> None:
        key = data.draw(st.sampled_from(self.finished_commands()), label="key")
        agent = data.draw(st.sampled_from(sorted(self.agents)), label="agent")
        if tags == self.commands[key]["tags"]:
            tags += "!"
        self.commands[key].update(agent=agent, tags=tags)
        assert self.client.command_revise(key, agent=agent, tags=tags) == (
            self.commands[key]
        )

    @rule(key=KEYS, agent=KEYS, tags=TEXT)
    def invalid_command_revise(self, key: int, agent: int, tags: str) -> None:
        if key not in self.finished_commands() or agent not in self.agents:
            self.expect_error(
                "command_revise", key=key, agent=agent, tags=tags,
            )

    def result_dump(self, command: int) -> None:
        expected = [
            row for key, row in sorted(self.results.items())
            if row["command"] == command
        ]
        assert self.client.result_dump(command) == expected

    def report_dump(self) -> None:
        expected = []
        for key, command in sorted(self.commands.items()):
            if command["timestamp"] < NOW - WINDOW:
                continue
            hits = [
                row["cache_hit"] for row in self.results.values()
                if row["command"] == key
            ]
            if not hits:
                hits = [None]
            for hit in hits:
                row = {"tags": command["tags"], "cache_hit": hit}
                if row not in expected:
                    expected.append(row)
        assert self.client.report_dump() == expected

    @rule(key=KEYS, timestamp=TIMES, tags=TEXT)
    def pending_command(self, key, timestamp, tags) -> None:
        """Подготовить незавершённую задачу для проверки левого JOIN."""
        if key in self.commands or not self.agents:
            return
        agent = min(self.agents)
        fields = {
            "timestamp": timestamp, "agent": agent, "argument": "pending.webm",
            "description": "pending", "tags": tags, "processing": 1,
        }
        self.server.app.model.add("command", key, fields)
        self.commands[key] = dict(fields, key=key)

    @rule(header=st.sampled_from(list(HEADERS)), wrong=st.booleans())
    def required_headers(self, header: str, wrong: bool) -> None:
        headers = dict(HEADERS)
        if wrong:
            headers[header] = "wrong"
        else:
            del headers[header]
        status, response = self.client.request(
            "POST", "dump-agent", headers=headers,
        )
        expected = HTTPStatus.NOT_ACCEPTABLE
        if header == "Content-Type":
            expected = HTTPStatus.UNSUPPORTED_MEDIA_TYPE
        assert status == expected
        assert response["ok"] is False

    @rule(count=st.integers(min_value=0, max_value=2))
    def header_priority(self, count: int) -> None:
        headers = dict(list(HEADERS.items())[:count])
        status, _ = self.client.request("POST", "dump-agent", headers=headers)
        expected = HTTPStatus.NOT_ACCEPTABLE
        if not count:
            expected = HTTPStatus.UNSUPPORTED_MEDIA_TYPE
        assert status == expected

    @rule(value=st.sampled_from([None, 42, "text"]))
    def invalid_xml_body(self, value) -> None:
        status, _ = self.client.request("PUT", "add-agent/9", body=value)
        assert status == HTTPStatus.BAD_REQUEST

    @rule(name=TEXT)
    def invalid_query(self, name: str) -> None:
        self.expect_error("agent_dump", unknown=name)
        status, _ = self.client.request("POST", "prune-agent")
        assert status == HTTPStatus.BAD_REQUEST
        status, _ = self.client.request("POST", "prune-command")
        assert status == HTTPStatus.BAD_REQUEST
        status, _ = self.client.request("POST", "dump-report", {"extra": name})
        assert status == HTTPStatus.BAD_REQUEST

    @rule(key=KEYS)
    def immutable_key_and_missing_fields(self, key: int) -> None:
        status, _ = self.client.request(
            "PUT", "add-agent/9", body={"key": key, "timestamp": NOW},
        )
        assert status == HTTPStatus.BAD_REQUEST
        status, _ = self.client.request("PUT", "add-agent/9", body={})
        assert status == HTTPStatus.BAD_REQUEST
        status, _ = self.client.request(
            "PUT", "revise-agent/9", query={"key": key},
        )
        assert status == HTTPStatus.BAD_REQUEST
        self.expect_error("command_revise", key=key, processing=0)

    @rule()
    def invalid_route(self) -> None:
        status, _ = self.client.request("POST", "unknown")
        assert status == HTTPStatus.NOT_FOUND
        status, _ = self.client.request("GET", "dump-agent")
        assert status == HTTPStatus.METHOD_NOT_ALLOWED
        status, _ = self.client.request("PUT", "add-agent")
        assert status == HTTPStatus.BAD_REQUEST

    @rule()
    def restart_server(self) -> None:
        """После перезапуска данные должны остаться на диске."""
        self.close_server()
        self.open_server()


class TestFileApi(HttpMachine.TestCase):
    pass


if __name__ == "__main__":
    unittest.main(verbosity=2)
