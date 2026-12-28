import json

import httpx2
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.config import Settings
from app.nebius import NebiusClient
from evals.pilot import mock, run
from evals.pilot.cases import CASE_IDS, load_cases
from evals.pilot.review import create_app
from evals.pilot.run import load_run, parse_answer, run_pilot
from evals.pilot.verdict import NOT_MEASURED, decide

OBSERVATION = {
    "start_s": 2,
    "end_s": 3,
    "object": "flap",
    "action": "tucked in",
    "visibility": "visible",
}


@pytest.fixture
def settings(tmp_path):
    return Settings(_env_file=None, database_path=tmp_path / "calls.sqlite3")


@pytest.fixture
def cases_file(tmp_path):
    folder = tmp_path / "cases"
    made = mock.make_cases(folder, "")
    data = [case.model_dump() for case, _ in made]
    for case in data:
        case |= {"manual": "SECRET-MANUAL", "expected_action": "SECRET-ANSWER"}
    path = folder / "cases.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


@pytest.fixture
def real_run(settings, cases_file, tmp_path, monkeypatch):
    """Run as if a key were set, with the network replaced."""

    def start(handler, **options):
        sent = []

        def handle(request):
            if request.url.path.endswith("/models"):
                return httpx2.Response(200, json={"data": [{"id": settings.nebius_model}]})
            sent.append(json.loads(request.content))
            return handler(sent[-1])

        class Client(NebiusClient):
            def __init__(self, *args):
                super().__init__(*args)
                self._http = httpx2.Client(
                    base_url="https://example.test/v1/", transport=httpx2.MockTransport(handle)
                )

        monkeypatch.setattr(run, "NebiusClient", Client)
        key = SecretStr("test-value-not-a-real-key")
        keyed = settings.model_copy(update={"nebius_api_key": key})
        folder = run_pilot(keyed, cases_file, results=tmp_path / "results", **options)
        return load_run(folder)[0], sent, folder

    return start


def reply(text=None, tokens=50_000):
    text = json.dumps({"observations": [OBSERVATION]}) if text is None else text
    usage = {"prompt_tokens": tokens, "completion_tokens": 100}
    choice = {"finish_reason": "stop", "message": {"content": text}}
    return httpx2.Response(200, json={"choices": [choice], "usage": usage})


def kinds(body):
    return {part["type"] for part in body["messages"][0]["content"]}


def test_mock_run_without_key_or_videos(settings, tmp_path):
    folder = run_pilot(settings, tmp_path / "none.json", results=tmp_path / "results")
    result, _ = load_run(folder)
    assert result["mock"] is True and folder.name.endswith("-MOCK")
    assert [c["id"] for c in result["cases"]] == list(CASE_IDS)
    assert all(c["status"] == "ok" and c["cost_usd"] is None for c in result["cases"])
    assert "MOCK" in result["cases"][0]["observations"][0]["action"]
    judged = dict.fromkeys(CASE_IDS, "correct")
    assert decide(result, judged)["decision"] == NOT_MEASURED


def test_mock_reasons(settings, cases_file):
    assert "NEBIUS_API_KEY" in run.why_mock(settings, cases_file)[0]
    (cases_file.parent / "paper_fold.mp4").unlink()
    assert "paper_fold.mp4" in run.why_mock(settings, cases_file)[0]


def test_only_the_video_is_sent(real_run):
    result, sent, folder = real_run(lambda body: reply())
    assert result["mock"] is False and len(sent) == 3
    assert all(kinds(body) == {"video_url", "text"} for body in sent)
    assert "SECRET" not in json.dumps(sent)
    case = result["cases"][0]
    assert (case["input_used"], case["time_overlap"], case["media_received"]) == (
        "video",
        True,
        True,
    )
    assert case["cost_usd"] == pytest.approx(50_000 * 0.3e-6 + 100 * 0.9e-6)
    assert "tucked in" in (folder / "paper_fold.video.response.txt").read_text(encoding="utf-8")


def test_refused_video_falls_back_to_labelled_images(real_run):
    def handler(body):
        if "video_url" in kinds(body):
            return httpx2.Response(400, text="video is not supported")
        return reply()

    result, sent, _ = real_run(handler)
    case = result["cases"][0]
    assert case["input_used"] == "frames" and case["status"] == "ok"
    assert [c["status"] for c in case["calls"]] == ["rejected_input", "ok"]
    # The refused call has no known cost, so the total is not known either.
    assert case["cost_usd"] is None
    content = sent[1]["messages"][0]["content"]
    assert [p["text"] for p in content if p.get("text", "").startswith("t=")][:2] == [
        "t=0.00s",
        "t=1.00s",
    ]


def test_ignored_video_is_an_input_failure(real_run):
    result, sent, _ = real_run(lambda body: reply(tokens=50))
    assert len(sent) == 6
    assert all(c["media_received"] is False for c in result["cases"])
    assert decide(result, dict.fromkeys(CASE_IDS, "wrong"))["decision"] == "fix_input"


def test_timeouts_do_not_fall_back(real_run):
    def handler(body):
        raise httpx2.ReadTimeout("slow")

    result, sent, _ = real_run(handler)
    assert len(sent) == 3
    assert {c["status"] for c in result["cases"]} == {"timeout"}
    assert decide(result, {})["decision"] == "fix_input"


def test_wrong_format_is_kept_for_a_person_to_read(real_run):
    result, _, _ = real_run(lambda body: reply("I see a flap."))
    case = result["cases"][0]
    assert (case["status"], case["observations"]) == ("format_error", None)
    assert case["answer_text"] == "I see a flap."


def test_parse_answer_accepts_a_code_block():
    text = json.dumps({"observations": [OBSERVATION]})
    assert len(parse_answer(f"```json\n{text}\n```")) == 1
    assert parse_answer("{}") is None and parse_answer("") is None


def test_case_file_needs_all_three(cases_file):
    data = json.loads(cases_file.read_text(encoding="utf-8"))
    cases_file.write_text(json.dumps(data[:2]), encoding="utf-8")
    with pytest.raises(ValueError, match="exactly one of each"):
        load_cases(cases_file)


C, W, U = "correct", "wrong", "cannot_tell"


@pytest.mark.parametrize(
    ("judged", "decision"),
    [
        ((C, None, None), "go_to_stage_2"),
        ((W, C, C), "change_paper_video"),
        ((W, C, W), "change_paper_video"),
        ((W, W, W), "stop_model_missed_all"),
        ((W, W, None), "needs_judgement"),
        ((U, C, C), "needs_judgement"),
    ],
)
def test_decisions(judged, decision):
    cases = [{"id": i, "answer_text": "x", "media_received": True} for i in CASE_IDS]
    judgements = {i: j for i, j in zip(CASE_IDS, judged, strict=True) if j}
    assert decide({"mock": False, "cases": cases}, judgements)["decision"] == decision


def test_paper_call_failure_is_not_a_model_miss():
    cases = [{"id": i, "answer_text": "x", "media_received": True} for i in CASE_IDS]
    cases[0]["answer_text"] = ""
    judged = {CASE_IDS[1]: C, CASE_IDS[2]: C}
    assert decide({"mock": False, "cases": cases}, judged)["decision"] == "fix_input"


def test_review_page_saves_judgements(real_run):
    _, _, folder = real_run(lambda body: reply())
    page = TestClient(create_app(folder), base_url="http://localhost")
    assert page.get("/").status_code == 200
    assert page.get("/video/paper_fold", headers={"Range": "bytes=0-9"}).status_code == 206
    body = {"case_id": "paper_fold", "value": "correct"}
    assert page.post("/api/judgements", json=body).json()["verdict"]["decision"] == "go_to_stage_2"
    assert load_run(folder)[1] == {"paper_fold": "correct"}
    assert page.post("/api/judgements", json=body | {"value": "maybe"}).status_code == 422
    assert page.get("/api/run", headers={"Host": "evil.example"}).status_code == 400
