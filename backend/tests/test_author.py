import json
import subprocess

import httpx2
import pytest
from fastapi.testclient import TestClient

from app import analysis
from app.author import get_settings
from app.config import Settings
from app.ffmpeg import find_ffmpeg
from app.main import app
from app.tasks import Tasks

MANUAL = "1. Fold the sheet.\n2. Open the pocket.\n3. Close the front."
NEW = {"title": "Box", "success_rule": "It stays shut.", "manual": MANUAL, "consent": True}


@pytest.fixture(scope="module")
def videos(tmp_path_factory):
    folder = tmp_path_factory.mktemp("videos")
    found = {}
    for name, seconds in (("short", 6), ("long", 130)):
        path = folder / f"{name}.mp4"
        source = f"testsrc=s=160x120:r=5:d={seconds}"
        command = [find_ffmpeg(), "-v", "error", "-nostdin", "-f", "lavfi", "-i", source]
        subprocess.run([*command, "-pix_fmt", "yuv420p", str(path)], check=True, timeout=60)
        found[name] = path.read_bytes()
    return found


@pytest.fixture
def settings(tmp_path):
    return Settings(_env_file=None, database_path=tmp_path / "data" / "app.sqlite3")


@pytest.fixture
def http(settings):
    app.dependency_overrides[get_settings] = lambda: settings
    yield TestClient(app)
    app.dependency_overrides.clear()


def register(http, video):
    task = http.post("/api/tasks", json=NEW).json()
    url = f"/api/tasks/{task['id']}"
    assert http.put(f"{url}/video", content=video).status_code == 200
    return url


@pytest.fixture
def asked(http, videos):
    """A task with three MOCK questions: two gaps and one conflict."""
    url = register(http, videos["short"])
    assert http.post(f"{url}/analyze").status_code == 202
    task = http.get(url).json()
    assert (task["state"], task["outcome"], task["mock"]) == ("done", "ok", True)
    assert [i["candidate"]["kind"] for i in task["items"]] == ["missing", "missing", "conflict"]
    return url


def answer(http, url, number, kind="required", reason="It opens.", **more):
    body = {"kind": kind, "reason": reason} | more
    return http.put(f"{url}/answers/c{number}", json=body)


def approve(http, url, number, text="Tuck the end in.", approval="approved", **more):
    body = {"new_text": text, "approval": approval} | more
    return http.put(f"{url}/changes/c{number}", json=body)


def lines(http, task):
    guide = http.get(f"/api/guides/{task['guide_id']}").json()
    return [[(p["origin"], p["text"]) for p in s["parts"]] for s in guide["steps"]]


ORIGINAL = [
    [("original", "Fold the sheet.")],
    [("original", "Open the pocket.")],
    [("original", "Close the front.")],
]


def test_consent_and_the_other_fields_are_required(http):
    for change in ({"consent": False}, {"title": " "}, {"success_rule": ""}, {"manual": "\n \n"}):
        assert http.post("/api/tasks", json=NEW | change).status_code == 422
    missing = {k: v for k, v in NEW.items() if k != "consent"}
    assert http.post("/api/tasks", json=missing).status_code == 422


def test_a_long_video_needs_a_chosen_part(http, videos):
    task = http.post("/api/tasks", json=NEW).json()
    url = f"/api/tasks/{task['id']}/video"
    response = http.put(url, content=videos["long"])
    assert (response.status_code, response.json()["detail"]) == (422, "video_too_long")
    response = http.put(url, params={"start_s": 20, "length_s": 10}, content=videos["long"])
    assert response.json()["duration_s"] == pytest.approx(10, abs=0.3)
    response = http.put(url, params={"start_s": 0, "length_s": 121}, content=videos["long"])
    assert response.status_code == 422


def test_bad_uploads_leave_nothing_behind(http, settings, monkeypatch):
    task = http.post("/api/tasks", json=NEW).json()
    url = f"/api/tasks/{task['id']}/video"
    assert http.put(url, content=b"not a video").json()["detail"] == "video_unreadable"
    monkeypatch.setattr("app.author.MAX_UPLOAD_BYTES", 10)
    assert http.put(url, content=b"x" * 11).status_code == 413
    assert list(settings.media_folder.iterdir()) == []
    assert http.get(f"/api/tasks/{task['id']}").json()["state"] == "needs_video"


def test_only_approved_changes_reach_the_guide(http, asked):
    """The main promise: every other state leaves the author's words as they were."""
    task = http.get(asked).json()
    assert http.get(f"/api/guides/{task['guide_id']}").status_code == 404
    http.post(f"{asked}/publish")
    assert lines(http, task) == ORIGINAL

    answer(http, asked, 1)
    answer(http, asked, 2)
    approve(http, asked, 2, approval="rejected")
    answer(http, asked, 3, "unsure")
    http.post(f"{asked}/publish")
    assert lines(http, task) == ORIGINAL

    approve(http, asked, 1)
    # Approved but not published yet.
    assert lines(http, task) == ORIGINAL
    assert http.get(asked).json()["guide_outdated"] is True
    http.post(f"{asked}/publish")
    assert lines(http, task) == [
        [("original", "Fold the sheet."), ("added", "Tuck the end in.")],
        *ORIGINAL[1:],
    ]

    approve(http, asked, 1, approval="pending")
    view = http.post(f"{asked}/publish").json()
    assert lines(http, task) == ORIGINAL
    assert (view["guide_version"], view["guide_outdated"]) == (3, False)


def test_a_new_answer_takes_the_approval_back(http, asked):
    answer(http, asked, 1)
    approve(http, asked, 1, "My own sentence.")
    view = answer(http, asked, 1, "conditional", "", condition="with thick paper").json()
    change = view["items"][0]["change"]
    assert (change["approval"], change["new_text"]) == ("pending", "My own sentence.")
    assert answer(http, asked, 1, "habit").json()["items"][0]["change"] is None


def test_reason_condition_and_test_stay_apart(http, asked):
    answer(http, asked, 1, reason="It holds the flap.", omission_result="It opened twice.")
    answer(http, asked, 2, "conditional", "", condition="with thick paper")
    approve(http, asked, 1, position="before")
    approve(http, asked, 2, "Press it.")
    task = http.post(f"{asked}/publish").json()
    steps = http.get(f"/api/guides/{task['guide_id']}").json()["steps"]
    added, original = steps[0]["parts"]
    assert (added["reason"], added["omission_result"]) == ("It holds the flap.", "It opened twice.")
    assert added["condition"] == "" and added["clip_ms"]
    # Nothing is made up for a line that did not change.
    assert original == {
        "origin": "original",
        "text": "Fold the sheet.",
        "reason": "",
        "condition": "",
        "omission_result": "",
        "clip_ms": None,
    }
    conditional = steps[1]["parts"][1]
    assert (conditional["condition"], conditional["reason"]) == ("with thick paper", "")


def test_a_confirmed_conflict_rewords_the_step_and_keeps_it(http, asked):
    answer(http, asked, 3)
    approve(http, asked, 3, "Close the front last.")
    task = http.post(f"{asked}/publish").json()
    assert lines(http, task) == [*ORIGINAL[:2], [("replaced", "Close the front last.")]]
    # The author's own words are still in the task.
    assert http.get(asked).json()["steps"][2]["text"] == "Close the front."


def test_missing_details_are_asked_for(http, asked):
    def code(response):
        return response.status_code, response.json()["detail"]

    assert code(answer(http, asked, 1, reason=" ")) == (409, "reason_needed")
    assert code(answer(http, asked, 1, "conditional")) == (409, "condition_needed")
    assert code(approve(http, asked, 1)) == (409, "not_proposed")
    answer(http, asked, 1)
    assert code(approve(http, asked, 1, " ")) == (409, "text_needed")
    assert code(answer(http, asked, 9)) == (404, "not_found")


def test_questions_are_not_replaced_by_a_second_look(http, asked, videos):
    assert http.post(f"{asked}/analyze").json()["detail"] == "already_asked"
    response = http.put(f"{asked}/video", content=videos["short"])
    assert response.json()["detail"] == "already_asked"


def test_a_failure_keeps_the_work_and_can_be_retried(http, videos, monkeypatch):
    url = register(http, videos["short"])
    real = analysis.mock_transport

    def slow(request):
        raise httpx2.ReadTimeout("slow")

    monkeypatch.setattr(analysis, "mock_transport", lambda *a: httpx2.MockTransport(slow))
    http.post(f"{url}/analyze")
    task = http.get(url).json()
    assert (task["state"], task["error"], len(task["steps"])) == ("failed", "timeout", 3)
    assert http.post(f"{url}/publish").json()["detail"] == "not_done"

    monkeypatch.setattr(analysis, "video_parts", lambda video: 1 / 0)
    http.post(f"{url}/analyze")
    assert http.get(url).json()["error"] == "internal"

    monkeypatch.undo()
    assert analysis.mock_transport is real
    http.post(f"{url}/analyze")
    assert http.get(url).json()["state"] == "done"


@pytest.mark.parametrize(
    ("answer_body", "outcome"),
    [
        ({"observations": [], "candidates": []}, "not_visible"),
        (
            {
                "observations": [
                    {
                        "start_s": 1,
                        "end_s": 2,
                        "object": "a",
                        "action": "b",
                        "visibility": "visible",
                    }
                ],
                "candidates": [],
            },
            "no_candidate",
        ),
    ],
)
def test_no_question_is_not_a_failure(http, videos, monkeypatch, answer_body, outcome):
    choice = {"finish_reason": "stop", "message": {"content": json.dumps(answer_body)}}
    transport = httpx2.MockTransport(lambda r: httpx2.Response(200, json={"choices": [choice]}))
    monkeypatch.setattr(analysis, "mock_transport", lambda *a: transport)
    url = register(http, videos["short"])
    http.post(f"{url}/analyze")
    task = http.get(url).json()
    assert (task["state"], task["outcome"], task["items"]) == ("done", outcome, [])


def test_an_interrupted_look_can_be_started_again(http, videos, settings):
    url = register(http, videos["short"])
    Tasks(settings.database_file).start(url.rsplit("/", 1)[1])
    assert http.post(f"{url}/analyze").json()["detail"] == "running"
    with TestClient(app):
        assert http.get(url).json()["error"] == "interrupted"


def test_delete_removes_everything(http, asked, settings):
    guide = http.post(f"{asked}/publish").json()["guide_id"]
    assert http.get(f"/api/guides/{guide}/video").headers["content-type"] == "video/mp4"
    assert http.delete(asked).status_code == 204
    assert list(settings.media_folder.iterdir()) == []
    for url in (asked, f"{asked}/video", f"/api/guides/{guide}", f"/api/guides/{guide}/video"):
        assert http.get(url).status_code == 404


def test_the_guide_does_not_reveal_the_author_link(http, asked):
    task = http.post(f"{asked}/publish").json()
    text = http.get(f"/api/guides/{task['guide_id']}").text
    assert task["id"] not in text and "candidate" not in text
