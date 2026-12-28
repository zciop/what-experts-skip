import json
import subprocess

import pytest
from pydantic import ValidationError

from app.ffmpeg import find_ffmpeg
from app.video import inspect
from evals.bench import cc4d
from evals.bench.clip import cut_all, find_original
from evals.bench.data import Annotation, Bench, DataError, Item, Manifest, Reserved, Source


def item(case_id="A1", recording="r1", set_name="A", **changes):
    values = {
        "case_id": case_id,
        "set": set_name,
        "dataset": "X",
        "recording_id": recording,
        "camera": "front",
        "kind": "deleted",
        "start_s": 1,
        "end_s": 4,
    }
    return Item(**values | changes)


def manifest(*items, reserved=()):
    found = Manifest(
        sources=[Source(dataset="X", url="u", license="l")],
        items=list(items),
        reserved_b=[Reserved(dataset="X", recording_id=r, kind="deleted") for r in reserved],
    )
    found.seal_b()
    return found


def note(**changes):
    values = {
        "case_id": "A1",
        "steps": ["open", "press", "close"],
        "deleted": 1,
        "answer_action": "press",
        "answer_start_s": 1,
        "answer_end_s": 2,
    }
    return Annotation(**values | changes)


def test_separate_recordings_are_fine():
    manifest(item(), item("D1", "r2", "dev"), reserved=["r3"]).check()


@pytest.mark.parametrize(
    "bad",
    [
        manifest(item(), item("A2", "r1", camera="side")),
        manifest(item(), item("D1", " R1 ", "dev")),
        manifest(item(), reserved=["r1"]),
        manifest(item("B1", "r1", "B"), reserved=["r2"]),
        manifest(item(), item()),
        manifest(item(dataset="unknown")),
        manifest(reserved=["r1", "R1"]),
    ],
)
def test_shared_recordings_and_bad_lists_are_refused(bad):
    with pytest.raises(DataError):
        bad.check()


def test_changing_the_sealed_set_is_noticed():
    changed = manifest(item(), reserved=["r2", "r3"])
    changed.reserved_b.pop()
    with pytest.raises(DataError, match="sealed"):
        changed.check()


def test_clips_are_two_minutes_at_most():
    item(start_s=0, end_s=120)
    with pytest.raises(ValidationError):
        item(start_s=0, end_s=121)


def test_the_manual_has_no_sign_of_the_deleted_step():
    assert note().manual() == "open\nclose"
    assert note(steps=[" a\nb ", ""], deleted=None).steps == ["a b"]


@pytest.mark.parametrize(
    "change",
    [
        {"deleted": None},
        {"deleted": 3},
        {"answer_action": " "},
        {"answer_end_s": 9},
        {"answer_start_s": 2, "answer_end_s": 1},
        {"steps": ["open"], "deleted": 0},
    ],
)
def test_incomplete_answers_are_found(change):
    assert note().problems(item()) == []
    assert note(**change).problems(item())


def test_unconfirmed_cases_are_not_used(tmp_path):
    bench = Bench(tmp_path)
    bench.save_manifest(manifest(item(), item("A2", "r2")))
    bench.save_annotations({"A1": note(confirmed=True), "A2": note(case_id="A2")})
    cases, problems = bench.ready("A")
    assert [i.case_id for i, _ in cases] == ["A1"]
    text = " ".join(problems)
    for expected in ("1 cases are not confirmed", "sending clips", "has not been cut", "40 needed"):
        assert expected in text


def test_cut_uses_the_right_part_of_the_right_file(tmp_path):
    bench = Bench(tmp_path / "bench")
    bench.save_manifest(manifest(item(), item("A2", "r2")))
    originals = tmp_path / "originals" / "X"
    originals.mkdir(parents=True)
    (originals / "r10_360p.mp4").write_bytes(b"another recording")
    source = "color=s=64x64:r=10:d=6"
    command = [find_ffmpeg(), "-v", "error", "-nostdin", "-f", "lavfi", "-i", source]
    subprocess.run([*command, str(originals / "r1_360p.mp4")], check=True, timeout=60)
    assert find_original(originals, "r1").name == "r1_360p.mp4"
    assert cut_all(bench, tmp_path / "originals") == (1, ["X/r2"])
    assert inspect(bench.clip(item())).duration_s == pytest.approx(3, abs=0.1)


def recording(errors=False, count=5, gap=0):
    steps = [
        {
            "description": f"Pour-Pour cup {n}",
            "start_time": n * 20.0,
            "end_time": n * 20.0 + 18 + gap,
            "has_errors": errors and n == 0,
        }
        for n in range(count)
    ]
    return {"steps": steps}


def test_select_makes_separate_unconfirmed_drafts(tmp_path):
    path = tmp_path / "steps.json"
    data = {f"r{n}": recording() for n in range(9)} | {"bad": recording(errors=True)}
    path.write_text(json.dumps(data), encoding="utf-8")
    found, drafts = cc4d.select(path, deleted=2, normal=2, dev=1, seed=1)
    found.check()
    assert (len(found.items), len(found.reserved_b)) == (5, 4)
    assert "bad" not in {i.recording_id for i in found.items}
    assert all(not d.confirmed and d.drafted_by == "tool" for d in drafts)
    assert all(not d.problems(i) for d, i in zip(drafts, found.items, strict=True))
    assert drafts[0].steps[0].startswith("Pour cup")
    with pytest.raises(ValueError, match="10 needed"):
        cc4d.select(path, deleted=3, normal=2, dev=0, seed=1)


def test_windows_never_cut_through_a_step():
    # Each step runs into the next one, so only the whole recording is clean.
    steps = recording(count=5, gap=5)["steps"]
    assert {(first, last) for first, _, last in cc4d.windows(steps)} == {(0, 4)}


@pytest.mark.parametrize(
    ("raw", "clean"),
    [
        ("Pour-Pour 1 egg", "Pour 1 egg"),
        ("Add-1/4 teaspoon salt to the bowl", "Add 1/4 teaspoon salt to the bowl"),
        ("slicing-Continue slicing with floss", "Continue slicing with floss"),
        ("remove-then carefully remove the liner", "Carefully remove the liner"),
        ("Heat oil in a heavy-bottomed pan", "Heat oil in a heavy-bottomed pan"),
    ],
)
def test_step_texts_read_like_a_manual(raw, clean):
    assert cc4d._clean(raw) == clean


def test_only_a_visible_action_that_is_said_once_is_deleted():
    texts = ["Cut-Cut onion", "Allow-Allow to cool", "Add-1 egg", "Stir-Stir it", "Add-Add 1 egg"]
    steps = [{"description": t} for t in texts]
    assert not cc4d.can_be_deleted(steps, (0, 1, 2))
    assert not cc4d.can_be_deleted(steps, (1, 2, 4))
    assert cc4d.can_be_deleted(steps, (1, 2, 3))
    assert cc4d.can_be_deleted(steps, (2, 3, 4))


def test_a_recording_without_a_visible_action_is_used_only_for_a_complete_manual(tmp_path):
    waiting = recording(count=3)
    for step in waiting["steps"]:
        step["description"] = "Allow-Allow to cool"
    path = tmp_path / "steps.json"
    data = {f"r{n}": recording() for n in range(2)} | {f"w{n}": waiting for n in range(2)}
    path.write_text(json.dumps(data), encoding="utf-8")
    found, _ = cc4d.select(path, deleted=1, normal=1, dev=0, seed=1)
    every = [*found.items, *found.reserved_b]
    assert {i.recording_id[0] for i in every if i.kind == "deleted"} == {"r"}
    with pytest.raises(ValueError, match="can be deleted"):
        cc4d.select(path, deleted=2, normal=0, dev=0, seed=1)
