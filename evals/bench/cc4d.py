"""Pick clips from the CaptainCook4D step annotations and write drafts for a person to check."""

import json
import random
from pathlib import Path

from app.video import MAX_DURATION_S
from evals.bench.data import Annotation, Item, Manifest, Reserved, Source

DATASET = "CaptainCook4D"
SOURCE = Source(
    dataset=DATASET,
    url="https://captaincook4d.github.io/captain-cook/",
    license="Apache-2.0 (stated on the project page)",
)


def _clean(text: str) -> str:
    """'Pour-Pour 1 egg' repeats its verb. Keep the sentence after the first dash."""
    head, dash, rest = text.partition("-")
    same = dash and rest.strip().casefold().startswith(head.strip().casefold())
    return " ".join((rest if same else text).split())


def windows(steps: list[dict]) -> list[tuple[int, int, int]]:
    """(first, target, last) where the target has a neighbour on each side and fits in two minutes.

    A step that is only partly inside would look like a missing action, so those are refused.
    """
    found = []
    for first in range(len(steps)):
        for last in range(first + 2, len(steps)):
            inside = steps[first : last + 1]
            start, end = steps[first]["start_time"], max(s["end_time"] for s in inside)
            if end - start > MAX_DURATION_S:
                break
            others = steps[:first] + steps[last + 1 :]
            if any(s["start_time"] < end and s["end_time"] > start for s in others):
                continue
            found += [(first, target, last) for target in range(first + 1, last)]
    return found


def _place(steps: list[dict], window: tuple[int, int, int]) -> float:
    """Where the target sits in the clip, from 0 (start) to 1 (end)."""
    first, target, last = window
    start = steps[first]["start_time"]
    length = max(s["end_time"] for s in steps[first : last + 1]) - start
    middle = (steps[target]["start_time"] + steps[target]["end_time"]) / 2
    return (middle - start) / length


def usable(recording: dict) -> tuple[list[dict], list[tuple[int, int, int]]]:
    steps = sorted(recording["steps"], key=lambda s: s["start_time"])
    if any(s["has_errors"] or not 0 <= s["start_time"] < s["end_time"] for s in steps):
        return steps, []
    return steps, windows(steps)


def select(annotations: Path, deleted: int, normal: int, dev: int, seed: int) -> tuple:
    """Return a manifest and drafts. Every recording is used once, for one set only."""
    data = json.loads(annotations.read_text(encoding="utf-8"))
    options = {rid: usable(recording) for rid, recording in sorted(data.items())}
    ids = [rid for rid, (_, found) in options.items() if found]
    need = 2 * (deleted + normal) + dev
    if len(ids) < need:
        raise ValueError(f"{len(ids)} usable recordings, {need} needed")
    rng = random.Random(seed)
    rng.shuffle(ids)
    kinds = ["deleted"] * deleted + ["normal"] * normal
    manifest, drafts = Manifest(sources=[SOURCE]), []
    plan = [("A", k) for k in kinds] + [("dev", "deleted")] * dev
    for number, (set_name, kind) in enumerate(plan, 1):
        rid = ids.pop()
        steps, found = options[rid]
        # Aim for a random place, or the answer would nearly always sit in the middle.
        aim = rng.random()
        first, target, last = min(found, key=lambda w: abs(_place(steps, w) - aim))
        inside = steps[first : last + 1]
        start, end = inside[0]["start_time"], max(s["end_time"] for s in inside)
        case_id = f"{set_name}-C{number:03}"
        manifest.items.append(
            Item(
                case_id=case_id,
                set=set_name,
                dataset=DATASET,
                recording_id=rid,
                camera="",
                kind=kind,
                start_s=round(start, 2),
                end_s=round(end, 2),
            )
        )
        answer = {}
        if kind == "deleted":
            answer = {
                "deleted": target - first,
                "answer_action": _clean(steps[target]["description"]),
                "answer_start_s": round(steps[target]["start_time"] - start, 2),
                "answer_end_s": round(steps[target]["end_time"] - start, 2),
            }
        texts = [_clean(s["description"]) for s in inside]
        drafts.append(Annotation(case_id=case_id, steps=texts, drafted_by="tool", **answer))
    manifest.reserved_b = [
        Reserved(dataset=DATASET, recording_id=ids.pop(), kind=kind) for kind in kinds
    ]
    manifest.seal_b()
    return manifest, drafts
