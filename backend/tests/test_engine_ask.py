import httpx2
import pytest
from engine_helpers import Script, make_client, reply

from app.engine.ask import EngineStop, ask
from app.engine.models import Drafts
from app.media import text_part

GOOD = {"candidates": []}
TEXT = [text_part("hello")]
MEDIA = [{"type": "video_url", "video_url": {"url": "data:"}}, *TEXT]


def run(tmp_path, content, *answers):
    script, calls = Script(*answers), []
    try:
        return ask(make_client(tmp_path, script), "test", content, Drafts, calls), calls, script
    except EngineStop as stop:
        return stop.status, calls, script


@pytest.mark.parametrize("broken", ["not json", reply(GOOD, finish="length"), reply("")])
def test_a_broken_answer_is_asked_again_once(tmp_path, broken):
    answer, calls, _ = run(tmp_path, TEXT, broken, GOOD)
    assert answer == Drafts(candidates=[])
    assert [c.status for c in calls] == ["format_error", "ok"]


def test_two_broken_answers_are_a_format_error(tmp_path):
    status, calls, script = run(tmp_path, TEXT, "no", "no", GOOD)
    assert status == "format_error"
    assert len(calls) == len(script.bodies) == 2


@pytest.mark.parametrize(
    ("answer", "status"),
    [
        (httpx2.ReadTimeout("slow"), "timeout"),
        (httpx2.Response(400), "unsupported_input"),
        (httpx2.Response(401), "call_failed"),
        (httpx2.ConnectError("down"), "call_failed"),
    ],
)
def test_other_failures_are_not_repeated(tmp_path, answer, status):
    found, calls, _ = run(tmp_path, TEXT, answer, GOOD)
    assert found == status and len(calls) == 1


def test_a_video_that_did_not_arrive_is_unsupported_input(tmp_path):
    assert run(tmp_path, MEDIA, reply(GOOD, prompt_tokens=10))[0] == "unsupported_input"
    assert run(tmp_path, TEXT, reply(GOOD, prompt_tokens=10))[0] == Drafts(candidates=[])
