import sqlite3

import httpx2
import pytest

from app.config import Settings
from app.nebius import NebiusClient

KEY = "test-value-not-a-real-key"
CONTENT = [{"type": "text", "text": "hello"}]


def answer(content="hi", usage=None, finish="stop"):
    choice = {"finish_reason": finish, "message": {"content": content}}
    return httpx2.Response(200, json={"choices": [choice], "usage": usage})


@pytest.fixture
def client_for(tmp_path, monkeypatch):
    """A client that counts as real, with the network replaced."""

    def build(handler, **values):
        settings = Settings(
            _env_file=None, nebius_api_key=KEY, database_path=tmp_path / "calls.sqlite3", **values
        )
        client = NebiusClient(settings)
        client._http = httpx2.Client(
            base_url="https://example.test/v1/", transport=httpx2.MockTransport(handler)
        )
        return client

    return build


def rows(client):
    with sqlite3.connect(client.settings.database_file) as db:
        db.row_factory = sqlite3.Row
        found = [dict(r) for r in db.execute("SELECT * FROM model_calls ORDER BY id")]
    db.close()
    return found


def test_a_call_is_recorded_with_its_cost(client_for):
    usage = {"prompt_tokens": 1_000_000, "completion_tokens": 100_000}
    client = client_for(lambda request: answer(usage=usage))
    result = client.chat("test", CONTENT, 100)
    assert (result.status, result.text) == ("ok", "hi")
    assert result.cost_usd == pytest.approx(0.39)
    (row,) = rows(client)
    assert row["cost_usd"] == pytest.approx(0.39)
    assert (row["mock"], row["status"], row["model"]) == (0, "ok", "nvidia/Nemotron-3.5-Super-VL")
    assert row["latency_ms"] is not None and row["created_at"]


def test_the_limit_stops_a_call_before_it_is_sent(client_for):
    sent = []
    client = client_for(lambda request: sent.append(1) or answer(), cost_limit_usd=0.1)
    assert client.chat("test", CONTENT, 100).status == "over_budget"
    assert sent == [] and rows(client) == []


def test_unknown_costs_count_as_the_highest_cost(client_for):
    # Each call can cost about $0.31, so only one fits under $0.50 when its cost is unknown.
    client = client_for(lambda request: answer(), cost_limit_usd=0.5)
    first = client.chat("test", CONTENT, 100)
    assert (first.status, first.cost_usd) == ("ok", None)
    assert client.chat("test", CONTENT, 100).status == "over_budget"


@pytest.mark.parametrize(
    ("code", "status"),
    [
        (400, "rejected_input"),
        (401, "unauthorized"),
        (429, "rate_limited"),
        (529, "http_error"),
    ],
)
def test_http_errors_are_told_apart_and_hide_the_key(client_for, code, status):
    client = client_for(lambda request: httpx2.Response(code, text=f"bad {KEY}"))
    result = client.chat("test", CONTENT, 100)
    assert result.status == status
    assert KEY not in result.raw + result.error + str(rows(client))


def test_other_failures_are_told_apart(client_for):
    def fail(error):
        def handler(request):
            raise error

        return handler

    cases = {
        "timeout": fail(httpx2.ReadTimeout("slow")),
        "connection_error": fail(httpx2.ConnectError("down")),
        "bad_response": lambda request: httpx2.Response(200, text="<html>"),
        "truncated": lambda request: answer("par", finish="length"),
        "empty": lambda request: answer(None),
    }
    for status, handler in cases.items():
        assert client_for(handler).chat("test", CONTENT, 100).status == status


def test_model_list_problems(client_for):
    listed = {"data": [{"id": "nvidia/Nemotron-3.5-Super-VL"}]}
    assert client_for(lambda r: httpx2.Response(200, json=listed)).model_problem() is None
    problem = client_for(lambda r: httpx2.Response(200, json={"data": []})).model_problem()
    assert "not in the model list" in problem
    assert "401" in client_for(lambda r: httpx2.Response(401)).model_problem()


def test_mock_calls_never_count_as_spending(tmp_path):
    settings = Settings(_env_file=None, database_path=tmp_path / "m.sqlite3", cost_limit_usd=0)
    usage = {"prompt_tokens": 5, "completion_tokens": 5}
    client = NebiusClient(settings, httpx2.MockTransport(lambda request: answer(usage=usage)))
    assert client.chat("test", CONTENT, 100).status == "ok"
    (row,) = rows(client)
    assert (row["mock"], row["reserved_usd"], row["cost_usd"]) == (1, 0, None)
