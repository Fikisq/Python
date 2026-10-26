"""HTTP-клиент: имена методов имеют вид таблица_действие."""

from http import HTTPStatus
from http.client import HTTPConnection
from urllib.parse import urlencode

from practice_2.src import xml_data


PREFIX = "/rest/api/v2.1/"
HEADERS = {
    "Content-Type": "application/xml",
    "Accept": "application/xml",
    "Accept-Language": "en",
}


class ApiError(Exception):
    def __init__(self, status: int, message: str) -> None:
        self.status = status
        super().__init__(message)


class ApiClient:
    def __init__(self, host="127.0.0.1", port=8052) -> None:
        self.host = host
        self.port = port

    def request(self, method, route, query=None, body=None, headers=None):
        """Отправить запрос и вернуть пару HTTP-код, словарь ответа."""
        path = PREFIX + route
        if query:
            path += "?" + urlencode(query)
        payload = b""
        if body is not None:
            payload = xml_data.encode(body, "record")
        if headers is None:
            headers = HEADERS
        connection = HTTPConnection(self.host, self.port, timeout=10)
        try:
            connection.request(method, path, payload, headers)
            response = connection.getresponse()
            return response.status, xml_data.decode(response.read())
        finally:
            connection.close()

    def call(self, method, route, query=None, body=None):
        status, response = self.request(method, route, query, body)
        if status != HTTPStatus.OK or not response["ok"]:
            raise ApiError(status, response["error"])
        return response["data"]

    def agent_add(self, key: int, timestamp: int):
        return self.call("PUT", "add-agent/" + str(key), body={
            "timestamp": timestamp,
        })

    def agent_prune(self, key: int):
        return self.call("POST", "prune-agent", {"key": key})

    def agent_dump(self, **filters):
        return self.call("POST", "dump-agent", filters)

    def agent_revise(self, key: int, **changes):
        return self.call("PUT", "revise-agent/" + str(key), changes)

    def command_add(self, key: int, **fields):
        return self.call("PUT", "add-command/" + str(key), body=fields)

    def command_prune(self, key: int):
        return self.call("POST", "prune-command", {"key": key})

    def command_dump(self, agent: int, **filters):
        return self.call("POST", "dump-command/" + str(agent), filters)

    def command_revise(self, key: int, **changes):
        return self.call("PUT", "revise-command/" + str(key), changes)

    def result_dump(self, command: int, **filters):
        return self.call("POST", "dump-result/" + str(command), filters)

    def report_dump(self):
        return self.call("POST", "dump-report")
