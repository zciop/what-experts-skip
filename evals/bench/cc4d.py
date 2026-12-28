"""Pick clips from the CaptainCook4D step annotations and write drafts for a person to check."""

import json
import random
import re
from pathlib import Path

from app.video import MAX_DURATION_S
from evals.bench.data import Annotation, Item, Manifest, Reserved, Source

DATASET = "CaptainCook4D"
SOURCE = Source(
    dataset=DATASET,
    url="https://captaincook4d.github.io/captain-cook/",
    license="Apache-2.0 (stated on the project page)",
)


# Waiting and heating show no action that a question could be about.
NO_ACTION = re.compile(
    r"(wait|allow|let|cook|continue cooking|continue to microwave|microwave|heat|melt|boil|saute"
    r"|simmer|stop|set aside|once the water has boiled)\b",
    re.IGNORECASE,
)


def _clean(text: str) -> str:
    """Texts start with their verb: 'Pour-Pour 1 egg', 'pour-Slowly pour it' or 'Add-1 egg'."""
    head, dash, rest = (part.strip() for part in text.partition("-"))
    if dash and re.search(rf"\b{re.escape(head)}\b", rest, re.IGNORECASE):
        text = rest
    elif dash and head.isalpha():
        text = f"{head} {rest}"
    text = " ".join(text.removeprefix("then ").split())
    return text[:1].upper() + text[1:]


def can_be_deleted(steps: list[dict], window: tuple[int, int, int]) -> bool:
    """The action must be visible, and no other step of the clip may still say it."""
    first, target, last = window
    texts = [_clean(s["description"]).casefold() for s in steps[first : last + 1]]
    answer = texts[target - first]
    return not NO_ACTION.match(answer) and texts.count(answer) == 1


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
    good = {rid: [w for w in options[rid][1] if can_be_deleted(options[rid][0], w)] for rid in ids}

    def take(kind: str) -> str:
        """The next recording. Only a deletion needs an action that can be deleted."""
        found = next((rid for rid in ids if kind == "normal" or good[rid]), None)
        if found is None:
            raise ValueError("too few recordings with an action that can be deleted")
        ids.remove(found)
        return found

    kinds = ["deleted"] * deleted + ["normal"] * normal
    manifest, drafts = Manifest(sources=[SOURCE]), []
    plan = [("A", k) for k in kinds] + [("dev", "deleted")] * dev
    # Deletions are harder to fill, so they choose first.
    chosen_b = {n: take(kind) for n, kind in enumerate(kinds) if kind == "deleted"}
    chosen = {n: take(kind) for n, (_, kind) in enumerate(plan) if kind == "deleted"}
    chosen |= {n: take(kind) for n, (_, kind) in enumerate(plan) if kind == "normal"}
    chosen_b |= {n: take(kind) for n, kind in enumerate(kinds) if kind == "normal"}
    for number, (set_name, kind) in enumerate(plan, 1):
        rid = chosen[number - 1]
        steps, found = options[rid]
        found = good[rid] or found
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
        Reserved(dataset=DATASET, recording_id=chosen_b[n], kind=kind)
        for n, kind in enumerate(kinds)
    ]
    manifest.seal_b()
    return manifest, drafts
