from email.parser import Parser
from json import dumps

from httplib2 import Response

BATCH_URI = "https://admin.googleapis.com/batch"


class MockHTTP:

    _recorded_requests = []
    _responses = {}

    def __init__(
        self,
        raise_on_unrecorded=True,
    ) -> None:
        self._recorded_requests = []
        self._responses = {}
        self.raise_on_unrecorded = raise_on_unrecorded

    def add_response(self, uri: str, body: str | dict = "", meta: dict | None = None, method="GET"):
        if isinstance(body, dict):
            body = dumps(body)
        self._responses[(uri, method.upper())] = (body, meta or {"status": "200"})

    def requests(self):
        return self._recorded_requests

    def request(
        self,
        uri,
        method="GET",
        body=None,
        headers=None,
        redirections=1,
        connection_type=None,
    ):
        key = (uri, method.upper())
        self._recorded_requests.append((uri, method, body, headers))
        if key == (BATCH_URI, "POST") and key not in self._responses:
            return self._batch(body, headers)
        if key not in self._responses and self.raise_on_unrecorded:
            raise AssertionError(key)
        body, meta = self._responses[key]
        return Response(meta), body.encode("utf-8")

    def _batch(self, body: str, headers: dict):
        """Dispatch each part of a batch request to the recorded responses"""
        boundary = "batch_mock"
        message = Parser().parsestr(f"content-type: {headers['content-type']}\r\n\r\n{body}")
        parts = []
        for part in message.get_payload():
            request_line, raw = part.get_payload().split("\n", 1)
            sub_method, path, _ = request_line.split(" ")
            sub = Parser().parsestr(raw)
            resp, content = self.request(
                f"https://{sub['Host']}{path}", sub_method, sub.get_payload() or None
            )
            content_id = part["Content-ID"].replace("<", "<response-", 1)
            parts.append(
                f"--{boundary}\r\nContent-Type: application/http\r\n"
                f"Content-ID: {content_id}\r\n\r\n"
                f"HTTP/1.1 {resp.status} OK\r\nContent-Type: application/json\r\n\r\n"
                f"{content.decode()}\r\n"
            )
        response = "".join(parts) + f"--{boundary}--"
        return (
            Response({"status": "200", "content-type": f"multipart/mixed; boundary={boundary}"}),
            response.encode("utf-8"),
        )
