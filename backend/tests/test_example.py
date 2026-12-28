import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app import example, tasks
from app.author import get_settings
from app.config import Settings
from app.main import app


@pytest.fixture
def settings(tmp_path):
    return Settings(_env_file=None, database_path=tmp_path / "data" / "app.sqlite3")


@pytest.fixture
def http(settings):
    app.dependency_overrides[get_settings] = lambda: settings
    yield TestClient(app)
    app.dependency_overrides.clear()


def publish(http, url):
    http.put(f"{url}/answers/c1", json={"kind": "required", "reason": "It opens."})
    http.put(f"{url}/changes/c1", json={"new_text": "Tuck it.", "approval": "approved"})
    return http.post(f"{url}/publish").json()


def test_the_example_works_without_key_and_model(http, monkeypatch):
    monkeypatch.setattr("app.nebius.NebiusClient.chat", lambda *a: pytest.fail("a call was made"))
    shown = http.get("/api/example").json()
    assert shown["steps"] and shown["question"] and shown["clip_ms"]
    assert http.get("/api/example/video").headers["content-type"] == "video/mp4"
    copy = http.post("/api/example").json()
    assert (copy["state"], copy["example"], copy["mock"]) == ("done", True, shown["mock"])
    guide = publish(http, f"/api/tasks/{copy['id']}")
    steps = http.get(f"/api/guides/{guide['guide_id']}").json()["steps"]
    assert "Tuck it." in [p["text"] for s in steps for p in s["parts"]]


def test_visitors_do_not_disturb_each_other(http):
    first, second = (http.post("/api/example").json() for _ in range(2))
    publish(http, f"/api/tasks/{first['id']}")
    assert http.get(f"/api/tasks/{second['id']}").json()["items"][0]["decision"] is None
    assert http.delete(f"/api/tasks/{first['id']}").status_code == 204
    assert http.get(f"/api/tasks/{second['id']}/video").status_code == 200


def test_a_mock_example_says_so():
    saved = example.load()
    if saved.result.mock:
        assert "MOCK" in saved.title
        assert all("MOCK" in c.question for c in saved.result.candidates)
    else:
        assert (example.FOLDER / "video.mp4").is_file()


def test_live_runs_stop_at_the_limit_and_the_example_goes_on(http, settings, monkeypatch):
    monkeypatch.setattr("app.author.analyze", lambda *a: None)
    # Only says that a key exists. No call is made in this test.
    settings.nebius_api_key = type(settings.nebius_api_key)("test-value-not-a-real-key")
    settings.live_runs_per_day = 1
    store = tasks.Tasks(settings.database_file)
    body = {"title": "a", "success_rule": "b", "manual": "c", "consent": True}
    urls = []
    for _ in range(2):
        task_id = http.post("/api/tasks", json=body).json()["id"]
        store.set_video(task_id, "none.mp4", 1)
        urls.append(f"/api/tasks/{task_id}/analyze")
    assert http.post(urls[0]).status_code == 202
    assert http.post(urls[1]).json()["detail"] == "daily_limit"
    assert http.post("/api/example").status_code == 201


def test_old_tasks_are_deleted_but_not_those_with_a_test(http, settings, monkeypatch):
    settings.task_days = 7
    body = {"title": "a", "success_rule": "b", "manual": "c", "consent": True}
    old = http.post("/api/tasks", json=body).json()["id"]
    copy = http.post("/api/example").json()["id"]
    tested = http.post("/api/example").json()["id"]
    publish(http, f"/api/tasks/{tested}")
    study = {"limit_s": 600, "people": 2, "delete_by": "2999-01-01", "rehearsal": True}
    assert http.post(f"/api/tasks/{tested}/studies", json=study).status_code == 201

    def after(days):
        class Later(tasks.datetime):
            @classmethod
            def now(cls, zone=None):
                return super().now(zone) + timedelta(days=days)

        with monkeypatch.context() as patch:
            patch.setattr(tasks, "datetime", Later)
            http.post("/api/example")
        return [http.get(f"/api/tasks/{t}").status_code for t in (old, copy, tested)]

    assert after(0) == [200, 200, 200]
    assert after(2) == [200, 404, 200]
    assert after(8) == [404, 404, 200]


def test_saving_drops_the_raw_answers(http, settings, tmp_path):
    video = http.get("/api/example/video").content
    body = {"title": "a", "success_rule": "b", "manual": "c\nd", "consent": True}
    task_id = http.post("/api/tasks", json=body).json()["id"]
    http.put(f"/api/tasks/{task_id}/video", content=video)
    http.post(f"/api/tasks/{task_id}/analyze")
    example.save(settings, task_id, tmp_path / "saved")
    text = (tmp_path / "saved" / "example.json").read_text(encoding="utf-8")
    saved = tasks.Example.model_validate_json(text)
    assert saved.result.mock and saved.result.candidates
    assert all(c.raw == "" for c in saved.result.calls)
    assert not (tmp_path / "saved" / "video.mp4").exists()


def test_safe_headers(http):
    headers = http.get("/api/status").headers
    assert "default-src 'self'" in headers["content-security-policy"]
    assert headers["referrer-policy"] == "no-referrer"
    assert http.get("/docs").status_code == 404


def test_a_database_from_an_earlier_version_still_opens(http, settings):
    body = {"title": "a", "success_rule": "b", "manual": "c", "consent": True}
    task_id = http.post("/api/tasks", json=body).json()["id"]
    with tasks.connect(settings.database_file) as db:
        db.execute("ALTER TABLE tasks DROP COLUMN example")
        db.execute("ALTER TABLE tasks DROP COLUMN answered_at")
    assert http.get(f"/api/tasks/{task_id}").json()["example"] is False
    assert http.post("/api/example").status_code == 201


def test_the_first_visitors_can_come_at_the_same_time(settings):
    with ThreadPoolExecutor(4) as pool:
        names = list(pool.map(lambda _: example._video(settings, example.load()), range(4)))
    assert len(set(names)) == 1
    assert [f.name for f in settings.media_folder.iterdir()] == names[:1]


def test_cleaning_goes_on_without_visitors_and_after_an_error(settings, monkeypatch):
    calls = []

    def clean_up(_):
        calls.append(1)
        if len(calls) == 2:
            raise OSError("disk")

    monkeypatch.setattr("app.main.CLEAN_EVERY_S", 0.01)
    monkeypatch.setattr("app.main.clean_up", clean_up)
    app.dependency_overrides[get_settings] = lambda: settings
    with TestClient(app):
        deadline = time.monotonic() + 5
        while len(calls) < 4 and time.monotonic() < deadline:
            time.sleep(0.01)
    app.dependency_overrides.clear()
    assert len(calls) >= 4
