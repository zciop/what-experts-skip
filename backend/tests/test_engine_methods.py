import subprocess

import httpx2
import pytest
from engine_helpers import Script, draft, make_client, seen

from app.engine.independent import run_independent
from app.engine.single import run_single
from app.engine.text_only import run_text_only
from app.ffmpeg import find_ffmpeg
from app.media import video_parts

MANUAL = "1. SECRET-MANUAL fold both flaps in.\n2. Raise the walls."
YES = {"checks": [{"group": 0, "shown": "yes"}]}


@pytest.fixture(scope="module")
def video(tmp_path_factory):
    path = tmp_path_factory.mktemp("video") / "a.mp4"
    source = "testsrc=size=64x64:rate=10:duration=6"
    command = [find_ffmpeg(), "-v", "error", "-nostdin", "-f", "lavfi", "-i", source]
    subprocess.run([*command, "-pix_fmt", "yuv420p", str(path)], check=True, timeout=60)
    return path


@pytest.fixture
def run(video, tmp_path):
    def start(method, *answers):
        script = Script(*answers)
        client = make_client(tmp_path, script)
        media = video_parts(video)
        if method == "text_only":
            result = run_text_only(client, MANUAL)
        elif method == "S":
            result = run_single(client, media, 6, MANUAL)
        else:
            result = run_independent(client, video, media, 6, MANUAL)
        assert result.method == method and result.mock is True
        assert len(result.calls) == len(script.bodies)
        return result, script.bodies

    return start


def answers(method, observations, drafts):
    """The answers a method needs up to the point where candidates are chosen."""
    if method == "text_only":
        return [{"candidates": drafts}]
    if method == "S":
        return [{"observations": observations, "candidates": drafts}]
    return [{"observations": observations}, {"candidates": drafts}]


@pytest.mark.parametrize("method", ["text_only", "S", "D"])
def test_every_method_returns_the_same_form(run, method):
    found = draft(observation=None if method == "text_only" else 0)
    result, _ = run(method, *answers(method, [seen()], [found]), YES)
    assert result.status == "ok"
    (candidate,) = result.candidates
    assert (candidate.step_id, candidate.kind, candidate.rank) == ("s1", "missing", 1)
    assert candidate.question.endswith("?")
    assert candidate.observation_id == (None if method == "text_only" else "o1")


@pytest.mark.parametrize("method", ["text_only", "S", "D"])
def test_nothing_missing(run, method):
    result, _ = run(method, *answers(method, [seen()], []))
    assert (result.status, result.candidates) == ("no_candidate", [])


@pytest.mark.parametrize("method", ["S", "D"])
@pytest.mark.parametrize("item", [seen(visibility="not_visible"), seen(start=50, end=51)])
def test_nothing_usable_was_seen(run, method, item):
    result, _ = run(method, *answers(method, [item], [draft()]))
    assert (result.status, result.candidates) == ("not_visible", [])


@pytest.mark.parametrize("method", ["text_only", "S", "D"])
@pytest.mark.parametrize(
    ("bad", "status"),
    [
        ([httpx2.ReadTimeout("slow")], "timeout"),
        ([httpx2.Response(400)], "unsupported_input"),
        (["broken", "broken"], "format_error"),
    ],
)
def test_failures_keep_their_reason(run, method, bad, status):
    result, _ = run(method, *bad)
    assert (result.status, result.candidates) == (status, [])


def test_text_only_never_sends_the_video(run):
    _, bodies = run("text_only", {"candidates": []})
    assert "video_url" not in bodies[0] and "image_url" not in bodies[0]


def test_first_call_has_only_the_video(run):
    result, bodies = run("D", {"observations": [seen()]}, {"candidates": [draft()]}, YES)
    assert result.status == "ok"
    assert "video_url" in bodies[0]
    for secret in ("SECRET-MANUAL", "Raise the walls", "step_id", "manual"):
        assert secret not in bodies[0]
    assert "SECRET-MANUAL" in bodies[1] and "video_url" not in bodies[1]
    assert "image_url" in bodies[2]


def test_the_second_look_uses_images_around_the_moment(run):
    _, bodies = run("D", {"observations": [seen(start=3, end=3.5)]}, {"candidates": [draft()]}, YES)
    assert "t=1.00s" in bodies[2] and "t=5.50s" in bodies[2]
    assert "t=0.50s" not in bodies[2] and "t=6.00s" not in bodies[2]


@pytest.mark.parametrize(
    "checks",
    [
        [{"group": 0, "shown": "unclear"}],
        [{"group": 0, "shown": "no"}],
        [],
        [{"group": 0, "shown": "yes"}, {"group": 0, "shown": "no"}],
    ],
)
def test_unconfirmed_candidates_are_dropped(run, checks):
    result, _ = run("D", {"observations": [seen()]}, {"candidates": [draft()]}, {"checks": checks})
    assert result.status == "no_candidate"
    assert [d.reason for d in result.dropped] == ["not_confirmed"]


def test_a_failed_second_look_gives_no_candidates(run):
    slow = httpx2.ReadTimeout("slow")
    result, _ = run("D", {"observations": [seen()]}, {"candidates": [draft()]}, slow)
    assert (result.status, result.candidates) == ("timeout", [])
    assert len(result.observations) == 1
