import json
import re
import subprocess
from collections import Counter
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from app import study as study_module
from app.author import get_settings
from app.config import Settings
from app.ffmpeg import find_ffmpeg
from app.main import app
from app.study import Answers, Person, summarize

LATER = (date.today() + timedelta(days=30)).isoformat()
NEW = {"limit_s": 600, "people": 4, "delete_by": LATER, "rehearsal": True}
FINE = {
    "help": False,
    "refolds": 1,
    "questions": 0,
    "late_mistake": False,
    "device_problem": False,
}


def person(seconds=None, **changes):
    values = {
        "group": "control",
        "outcome": "done",
        "elapsed_s": seconds,
        "answers": Answers(**FINE),
        "has_photos": True,
        "grade": "complete",
    }
    return Person(**values | changes)


# --- Counting ---


def test_an_unfinished_try_counts_as_the_limit():
    people = [person(240), person(360), person(600, outcome="timeout", grade=None)]
    result = summarize(people, 600)["control"]
    assert (result.mean_s, result.successes, result.people) == (400, 2, 3)
    assert [p.seconds for p in result.points] == [240, 360, 600]


@pytest.mark.parametrize(
    "change",
    [
        {"grade": "incomplete"},
        {"answers": Answers(**FINE | {"help": True})},
        {"outcome": "gave_up"},
        {"outcome": "lost", "elapsed_s": None},
        {"elapsed_s": 601},
        {"grade": "unclear"},
        {"has_photos": False, "grade": None},
        {"answers": None},
    ],
)
def test_only_a_checked_success_without_help_keeps_its_time(change):
    result = summarize([person(100), person(100).model_copy(update=change)], 600)
    assert (result["control"].mean_s, result["control"].successes) == (350, 1)


def test_results_that_cannot_be_checked_are_shown_apart():
    people = [person(200), person(100, grade="unclear"), person(100, answers=None)]
    result = summarize(people, 600)["control"]
    assert (result.unverified, result.mean_checked_s) == (2, 200)
    assert round(result.mean_s) == 467


def test_an_empty_group_has_no_number():
    assert summarize([person(1)], 600)["treatment"].mean_s is None


# --- The whole path ---


@pytest.fixture(scope="module")
def video(tmp_path_factory):
    path = tmp_path_factory.mktemp("video") / "v.mp4"
    source = "testsrc=s=160x120:r=5:d=6"
    command = [find_ffmpeg(), "-v", "error", "-nostdin", "-f", "lavfi", "-i", source]
    subprocess.run([*command, "-pix_fmt", "yuv420p", str(path)], check=True, timeout=60)
    return path.read_bytes()


@pytest.fixture(scope="module")
def picture(tmp_path_factory):
    """A photo with a location inside, as phones make them."""
    path = tmp_path_factory.mktemp("photo") / "p.jpg"
    source = "testsrc=s=320x240:d=1"
    command = [find_ffmpeg(), "-v", "error", "-nostdin", "-f", "lavfi", "-i", source]
    subprocess.run([*command, "-frames:v", "1", str(path)], check=True, timeout=60)
    data = path.read_bytes()
    note = b"Exif\x00\x00GPS-SECRET-PLACE"
    return data[:2] + b"\xff\xe1" + (len(note) + 2).to_bytes(2, "big") + note + data[2:]


@pytest.fixture
def settings(tmp_path):
    return Settings(_env_file=None, database_path=tmp_path / "data" / "app.sqlite3")


@pytest.fixture
def http(settings):
    app.dependency_overrides[get_settings] = lambda: settings
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def clock(monkeypatch):
    now = [1_800_000_000.0]
    monkeypatch.setattr(study_module.time, "time", lambda: now[0])

    def move(seconds):
        now[0] += seconds

    return move


@pytest.fixture
def task(http, video):
    body = {"title": "Box", "success_rule": "Shut.", "manual": "Fold.\nClose.", "consent": True}
    url = f"/api/tasks/{http.post('/api/tasks', json=body).json()['id']}"
    http.put(f"{url}/video", content=video)
    http.post(f"{url}/analyze")
    http.put(f"{url}/answers/c1", json={"kind": "required", "reason": "It opens."})
    http.put(f"{url}/changes/c1", json={"new_text": "Tuck it.", "approval": "approved"})
    http.post(f"{url}/publish")
    return url


@pytest.fixture
def study(http, task, clock):
    return http.post(f"{task}/studies", json=NEW).json()


class Player:
    def __init__(self, http, code, name="one"):
        self.http, self.url = http, f"/api/trials/{code}"
        self.session = f"session-{name}-{code}-xxxxxxxxxxxx"
        self.headers = {"X-Session": self.session}

    def start(self, experience="little", **changes):
        body = {
            "session": self.session,
            "consent": True,
            "first_time": True,
            "experience": experience,
            "device": "phone",
        }
        return self.http.post(f"{self.url}/start", json=body | changes)

    def look(self):
        return self.http.get(self.url, headers=self.headers).json()

    def finish(self, elapsed, outcome="done"):
        body = {"session": self.session, "outcome": outcome, "elapsed_s": elapsed}
        return self.http.post(f"{self.url}/finish", json=body)

    def report(self, picture, **changes):
        self.http.put(f"{self.url}/answers", headers=self.headers, json=FINE | changes)
        for name in ("top", "angle"):
            response = self.http.put(
                f"{self.url}/photos/{name}", headers=self.headers, content=picture
            )
        return response


def players(http, study):
    return [Player(http, c["code"]) for c in study["codes"]]


def test_groups_are_balanced_inside_each_experience_level(http, task, clock):
    study = http.post(f"{task}/studies", json=NEW | {"people": 16}).json()
    found = {"little": Counter(), "often": Counter()}
    for n, player in enumerate(players(http, study)):
        experience = "often" if n % 2 else "little"
        found[experience][player.start(experience).json()["full_video"]] += 1
    assert found == {"little": {True: 4, False: 4}, "often": {True: 4, False: 4}}


def test_each_group_gets_only_its_own_material(http, study):
    for player in players(http, study):
        trial = player.start().json()
        texts = [p["text"] for s in trial["steps"] for p in s["parts"]]
        assert texts == (
            ["Fold.", "Close."] if trial["full_video"] else ["Fold.", "Tuck it.", "Close."]
        )
        assert "control" not in json.dumps(trial) and "treatment" not in json.dumps(trial)


def test_nothing_is_shown_before_consent(http, study):
    player = players(http, study)[0]
    before = player.look()
    assert (before["state"], before["steps"]) == ("new", None)
    assert http.get(f"{player.url}/video", params={"session": "x"}).status_code == 409
    for change in ({"consent": False}, {"first_time": False}):
        assert player.start(**change).status_code == 422
    assert player.look()["state"] == "new"


def test_refresh_keeps_the_timer_and_a_second_device_is_refused(http, study, clock):
    player = players(http, study)[0]
    first = player.start().json()
    clock(100)
    again = player.start().json()
    assert again["steps"] == first["steps"]
    assert player.look()["elapsed_s"] == 100
    other = Player(http, player.url.rsplit("/", 1)[1], "two")
    assert other.start().json()["detail"] == "code_in_use"
    assert (other.look()["state"], other.look()["steps"]) == ("in_use", None)
    assert other.finish(5).status_code == 409


def test_a_report_after_a_lost_connection_keeps_the_time_of_the_button(http, study, clock):
    player = players(http, study)[0]
    player.start()
    clock(500)
    player.finish(200)
    # The same report again, or a different one, changes nothing.
    assert player.finish(10, "gave_up").json()["outcome"] == "done"
    results = finish_study(http, study, [player])
    group = next(g for g in results.values() if g["people"])
    assert (group["late_reports"], group["outcomes"]) == (1, {"done": 1})


def finish_study(http, study, done, picture=None):
    """Grade every photo as complete and return the results."""
    if picture:
        for player in done:
            player.report(picture)
    while (state := http.get(f"/api/grading/{study['grader_key']}").json())["ref"]:
        url = f"/api/grading/{study['grader_key']}/{state['ref']}"
        http.post(url, json={"grade": "complete"})
    return http.get(f"/api/studies/{study['id']}").json()["results"]


def test_impossible_and_late_times(http, study, clock):
    first, second, third, _ = players(http, study)
    for player in (first, second, third):
        player.start()
    clock(50)
    first.finish(9999)
    clock(700)
    assert second.finish(650).json()["outcome"] == "timeout"
    assert third.finish(600, "timeout").json()["outcome"] == "timeout"
    seconds = [p["seconds"] for g in finish_study(http, study, []).values() for p in g["points"]]
    assert seconds == [600, 600, 600]


def test_silence_is_waited_for_and_then_counted_as_lost(http, study, clock):
    player = players(http, study)[0]
    player.start()
    url = f"/api/studies/{study['id']}"
    assert http.get(url).json()["results"] is None
    clock(600 + study_module.GRACE_S + 1)
    overview = http.get(url).json()
    assert overview["codes"][0]["state"] == "lost"
    assert sum(g["outcomes"].get("lost", 0) for g in overview["results"].values()) == 1


def test_the_full_path_gives_a_mean_and_hides_the_group_until_the_end(http, study, clock, picture):
    everyone = players(http, study)
    for player in everyone:
        player.start()
    clock(400)
    for player, seconds in zip(everyone, (240, 360, 240, 360), strict=True):
        player.finish(seconds)
        player.report(picture)
    url = f"/api/studies/{study['id']}"
    before = http.get(url)
    assert (before.json()["ungraded"], before.json()["results"]) == (4, None)
    grading = http.get(f"/api/grading/{study['grader_key']}").text
    for text in (before.text, grading):
        assert "control" not in text and "treatment" not in text
    assert not any(c["code"] in grading for c in study["codes"])
    results = finish_study(http, study, everyone)
    assert sum(g["successes"] for g in results.values()) == 4
    assert sum(g["mean_s"] for g in results.values()) == 600


def test_an_unclear_photo_can_be_taken_again(http, study, clock, picture):
    player = players(http, study)[0]
    player.start()
    clock(100)
    player.finish(90)
    player.report(picture)
    key = f"/api/grading/{study['grader_key']}"
    ref = http.get(key).json()["ref"]
    http.post(f"{key}/{ref}", json={"grade": "unclear"})
    assert player.look()["retake"] is True
    assert player.report(picture).json()["retake"] is False
    http.post(f"{key}/{ref}", json={"grade": "incomplete"})
    assert player.report(picture).json()["detail"] == "already_graded"


def test_photos_lose_their_details(http, study, clock, picture, settings):
    player = players(http, study)[0]
    player.start()
    url = f"{player.url}/photos/top"
    assert http.put(url, headers=player.headers, content=picture).json()["detail"] == "not_finished"
    player.finish(1)
    bad = http.put(url, headers=player.headers, content=b"<svg/>")
    assert (bad.status_code, bad.json()["detail"]) == (422, "photo_unreadable")
    player.report(picture)
    key = f"/api/grading/{study['grader_key']}"
    ref = http.get(key).json()["ref"]
    saved = http.get(f"{key}/{ref}/top")
    assert saved.content.startswith(b"\xff\xd8\xff") and b"SECRET" not in saved.content
    assert saved.headers["cache-control"] == "no-store"
    assert b"SECRET" not in settings.database_file.read_bytes()


def test_withdrawal_deletes_everything_about_the_person(http, study, clock, picture, settings):
    player = players(http, study)[0]
    player.start()
    player.finish(1)
    player.report(picture)
    assert player.session.encode() in settings.database_file.read_bytes()
    assert http.delete(player.url, headers=player.headers).status_code == 204
    assert http.get(player.url, headers=player.headers).status_code == 404
    assert player.session.encode() not in settings.database_file.read_bytes()
    overview = http.get(f"/api/studies/{study['id']}").json()
    assert (overview["withdrawn"], len(overview["codes"]), overview["results"]) == (1, 3, None)


def test_a_mock_guide_is_only_for_practice(http, task):
    def refused(**changes):
        return http.post(f"{task}/studies", json=NEW | changes).json()["detail"]

    assert refused(rehearsal=False) == "mock_guide"
    assert refused(delete_by=date.today().isoformat()) == "date_passed"
    http.put(f"{task}/changes/c1", json={"new_text": "Tuck it.", "approval": "pending"})
    assert refused() == "guide_needed"
    http.post(f"{task}/publish")
    assert refused() == "same_material"


def test_photos_are_deleted_on_time(http, study, clock, picture, settings, monkeypatch):
    player = players(http, study)[0]
    player.start()
    player.finish(1)
    player.report(picture)
    finish_study(http, study, [])

    class Tomorrow(date):
        @classmethod
        def today(cls):
            return date.fromisoformat(LATER) + timedelta(days=1)

    monkeypatch.setattr(study_module, "date", Tomorrow)
    overview = http.get(f"/api/studies/{study['id']}").json()
    assert sum(g["successes"] for g in overview["results"].values()) == 1
    assert http.get(f"/api/grading/{study['grader_key']}").json()["total"] == 0
    assert players(http, study)[1].look()["state"] == "over"


def test_stills_exist_only_for_scenes_of_the_guide(http, task):
    guide_id = http.get(task).json()["guide_id"]
    url = f"/api/guides/{guide_id}"
    parts = [p for s in http.get(url).json()["steps"] for p in s["parts"] if p["clip_ms"]]
    middle = sum(parts[0]["clip_ms"]) // 2
    assert http.get(f"{url}/still/{middle}").content.startswith(b"\xff\xd8\xff")
    assert http.get(f"{url}/still/{middle + 1}").status_code == 404
    http.delete(task)
    assert http.get(f"{url}/still/{middle}").status_code == 404


def test_no_name_or_contact_field_exists():
    fields = " ".join(re.findall(r"^    (\w+) ", study_module.STUDY_SCHEMA, re.M))
    for word in ("name", "mail", "phone", "address", "ip"):
        assert word not in fields.split()
