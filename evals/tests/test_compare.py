import json

import pytest

from app.config import Settings
from evals.compare import print_report, run_compare


@pytest.mark.parametrize("media", ["video", "frames"])
def test_mock_run_covers_every_case_and_method(tmp_path, capsys, media):
    settings = Settings(_env_file=None, database_path=tmp_path / "calls.sqlite3")
    folder = run_compare(settings, tmp_path / "none.json", media, results=tmp_path / "results")
    run = json.loads((folder / "result.json").read_text(encoding="utf-8"))
    assert run["mock"] is True and folder.name.endswith("-MOCK")
    assert [r["method"] for r in run["results"]] == ["text_only", "S", "D"] * 3
    assert all(r["mock"] and r["status"] == "ok" for r in run["results"])
    assert all(r["cost_usd"] is None for r in run["results"])
    assert [len(r["calls"]) for r in run["results"][:3]] == [1, 1, 3]
    print_report(folder)
    printed = capsys.readouterr().out
    assert "MOCK RUN" in printed and "미측정" in printed
