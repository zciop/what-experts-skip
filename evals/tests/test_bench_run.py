import httpx2
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.nebius import NebiusClient
from evals.bench import __main__ as cli
from evals.bench.data import Bench, DataError
from evals.bench.mock import answer, make_bench, run_mock
from evals.bench.run import BenchRun, fingerprint, highest_cost, run_cases
from evals.bench.score import decide
from evals.bench.web import annotate_app, judge_app


@pytest.fixture
def settings(tmp_path):
    return Settings(_env_file=None, database_path=tmp_path / "calls.sqlite3")


@pytest.fixture(scope="module")
def finished(tmp_path_factory):
    """The complete made-up test, run once for this file."""
    folder = tmp_path_factory.mktemp("bench")
    settings = Settings(_env_file=None, database_path=folder / "calls.sqlite3")
    return run_mock(settings, folder / "run")


def small(settings, tmp_path, handler, count=2, limit=None):
    bench = make_bench(tmp_path / "data")
    cases = bench.ready("A")[0][:count]
    header = {"mock": True, "media": "video", "set": "A"}
    header["fingerprint"] = fingerprint(settings, "video", cases)
    run = BenchRun.open(tmp_path / "run", header, cases)
    client = NebiusClient(settings, httpx2.MockTransport(handler))
    run_cases(client, bench, run, cases, limit)
    return bench, run, cases, header


def test_the_mock_test_runs_to_the_end_and_measures_nothing(finished, capsys):
    run = BenchRun(finished.folder)
    tallies = run.tallies()
    assert (tallies["S"].action_hits, tallies["S"].grounded_hits) == (40, 40)
    assert (tallies["text_only"].grounded_hits, tallies["D"].failed) == (0, 0)
    # The same counts would give a decision, but a mock run never does.
    assert decide(tallies, 1)[0] != "미측정"
    assert run.decision()[0] == "미측정"
    cli.print_report(run)
    printed = capsys.readouterr().out
    assert "MOCK RUN" in printed and "MOCK-1: 20" in printed and "MOCK-2: 20" in printed


def test_answers_are_not_asked_for_twice_and_failures_are(settings, tmp_path):
    calls = []

    def handler(request):
        calls.append(1)
        if len(calls) == 1:
            raise httpx2.ReadTimeout("slow")
        return answer(request)

    bench, run, cases, _ = small(settings, tmp_path, handler, count=1)
    case_id = cases[0][0].case_id
    results = run.data["cases"][case_id]["results"]
    assert (results["text_only"]["status"], len(calls)) == ("timeout", 5)
    assert run.tallies()["text_only"].failed == 1
    run = BenchRun(run.folder)
    client = NebiusClient(settings, httpx2.MockTransport(handler))
    assert run_cases(client, bench, run, cases) == 1
    assert len(calls) == 6
    text_only = run.data["cases"][case_id]["results"]["text_only"]
    assert text_only["status"] == "ok"
    assert [t["status"] for t in text_only["earlier_tries"]] == ["timeout"]
    assert run_cases(client, bench, run, cases) == 0


def test_batches(settings, tmp_path):
    _, run, _, _ = small(settings, tmp_path, answer, count=3, limit=2)
    assert sum(bool(c["results"]) for c in run.data["cases"].values()) == 2


def test_a_changed_answer_cannot_be_mixed_in(settings, tmp_path):
    _, run, cases, header = small(settings, tmp_path, answer, count=1)
    item, note = cases[0]
    changed = [(item, note.model_copy(update={"answer_action": "else"}))]
    header = header | {"fingerprint": fingerprint(settings, "video", changed)}
    with pytest.raises(DataError, match="cannot be mixed"):
        BenchRun.open(run.folder, header, changed)


def test_judging_hides_the_method_and_shows_times_last(settings, tmp_path):
    bench, run, _, _ = small(settings, tmp_path, answer, count=1)
    page = TestClient(judge_app(bench, run.folder), base_url="http://localhost")
    seen = []
    state = page.get("/api/next").json()
    while state["phase"] == "action":
        seen.append(state)
        assert "time" not in state["current"] and "answer_time" not in state["current"]
        url = f"/api/judgements/{state['current']['item_id']}"
        assert page.post(url, json={}).status_code == 422
        state = page.post(url, json={"hit": True}).json()
    assert len(seen) == 3
    # The text-only hit has no time, so only two questions are left.
    assert (state["phase"], state["left"]) == ("time", 2)
    for _ in range(2):
        seen.append(state)
        url = f"/api/judgements/{state['current']['item_id']}"
        state = page.post(url, json={"grounded": True}).json()
    assert state["phase"] == "done"
    for word in ("text_only", '"S"', '"D"', "method"):
        assert word not in str(seen).replace("'", '"')
    assert [t.grounded_hits for t in BenchRun(run.folder).tallies().values()] == [0, 1, 1]
    assert page.post(url, json={"grounded": True}).status_code == 409


def test_confirming_needs_a_complete_answer(tmp_path):
    bench = make_bench(tmp_path)
    page = TestClient(annotate_app(bench), base_url="http://localhost")
    row = page.get("/api/cases").json()[0]["annotation"]
    url = f"/api/annotations/{row['case_id']}"
    assert page.put(url, json=row | {"answer_action": ""}).status_code == 409
    assert page.put(url, json=row | {"answer_action": "", "confirmed": False}).status_code == 200
    assert bench.annotations()[row["case_id"]].confirmed is False
    assert page.get(f"/video/{row['case_id']}").status_code == 200
    assert page.get("/", headers={"Host": "evil.example"}).status_code == 400


def test_nothing_is_sent_without_approval(settings, tmp_path, monkeypatch, capsys):
    bench = make_bench(tmp_path / "data")
    monkeypatch.setattr(cli, "NebiusClient", lambda *a: pytest.fail("a call was made"))
    args = type("Args", (), {"set": "A", "media": "video", "batch": 20, "approve_cost": False})
    cli.start(settings, bench, args)
    printed = capsys.readouterr().out
    assert "Nothing was sent" in printed and "미측정" in printed
    assert f"${highest_cost(settings, 60):.2f}" in printed


def test_set_b_waits_for_a_retest(settings, tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "run_folder", lambda name, mock=False: tmp_path / name)
    args = type("Args", (), {"set": "B"})
    with pytest.raises(DataError, match="second test"):
        cli.start(settings, Bench(tmp_path), args)
