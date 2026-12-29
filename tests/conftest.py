import json
import threading
import urllib.error
import urllib.request

import pytest

import fly
from fly.server import make_server


@pytest.fixture
def penguins():
    return fly.open(fly.sample())


@pytest.fixture
def people():
    return fly.table("people", {"name": ["Ana", "Ben", "Cy", None], "age": [34, 51, None, 28], "sex": ["F", "M", "M", "F"]})


def contents(t):
    """Everything about a table, for comparing two of them."""
    return (t.name, t.row_count, t.selected_rows, t.excluded_rows,
            [(t.column_settings(c), t.column_values(c)) for c in t.column_names])


class Client:
    """Talks to the API the way another program would."""

    def __init__(self, port, token="test-token"):
        self.address, self.token = f"http://127.0.0.1:{port}/api/", token

    def __call__(self, path, body=None, expect=200, **headers):
        request = urllib.request.Request(self.address + path, None if body is None else json.dumps(body).encode(),
                                         {"X-Fly-Token": self.token, **headers})
        try:
            with urllib.request.urlopen(request, timeout=20) as reply:
                status, data = reply.status, json.load(reply)
        except urllib.error.HTTPError as e:
            status, data = e.code, json.load(e)
        assert status == expect, data
        return data


@pytest.fixture
def server():
    s = make_server(token="test-token")
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s
    s.shutdown()
    s.server_close()


@pytest.fixture
def api(server):
    return Client(server.server_address[1])
