import hashlib
import json
import random
from pathlib import Path
from tempfile import TemporaryDirectory

from app.config import Settings
from app.engine import independent, prompts, single, text_only
from app.engine.ask import MAX_TOKENS
from app.engine.models import EngineResult
from app.media import MediaKind, frame_parts, video_parts
from app.nebius import NebiusClient, worst_case_usd
from app.video import inspect
from evals.bench.data import Annotation, Bench, DataError, Item, SetName
from evals.bench.score import ANSWERED, METHODS, Judgement, Tally, decide, tally
from evals.pilot.run import save_json

RESULTS = Path(__file__).resolve().parents[1] / "results" / "bench"
CALLS_PER_CASE = {"text_only": 1, "S": 1, "D": 3}


def fingerprint(settings: Settings, media: MediaKind, cases: list[tuple[Item, Annotation]]) -> str:
    """Changes when a prompt, a rule, the model or an answer changes."""
    digest = hashlib.sha256()
    folder = Path(prompts.__file__).parent
    for source in [*sorted(folder.glob("*.py")), folder.parent / "media.py"]:
        digest.update(source.read_bytes().replace(b"\r\n", b"\n"))
    digest.update(f"{settings.nebius_model}|{media}|{MAX_TOKENS}".encode())
    for item, note in sorted(cases, key=lambda c: c[0].case_id):
        digest.update((item.model_dump_json() + note.model_dump_json()).encode())
    return digest.hexdigest()


def highest_cost(settings: Settings, case_count: int) -> float:
    """Every call full, and every answer asked twice. Real calls should cost far less."""
    calls = case_count * sum(CALLS_PER_CASE.values()) * 2
    return calls * worst_case_usd(settings, MAX_TOKENS)


def measured_cost(compare_results: Path, case_count: int) -> float | None:
    """Scale up the newest real run of evals.compare. None when there is none."""
    for path in sorted(compare_results.glob("*/result.json"), reverse=True):
        run = json.loads(path.read_text(encoding="utf-8"))
        costs = [r["cost_usd"] for r in run["results"]]
        if not run["mock"] and costs and None not in costs:
            return sum(costs) / (len(costs) / len(METHODS)) * case_count
    return None


class BenchRun:
    """One scored run. Answers are saved after every call and are never asked for twice."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.data = json.loads((folder / "run.json").read_text(encoding="utf-8"))
        path = folder / "judgements.json"
        saved = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
        self.judgements = {key: Judgement(**value) for key, value in saved.items()}

    @classmethod
    def open(cls, folder: Path, header: dict, cases: list[tuple[Item, Annotation]]) -> "BenchRun":
        if (folder / "run.json").is_file():
            run = cls(folder)
            if run.data["fingerprint"] != header["fingerprint"]:
                raise DataError(
                    "a prompt, rule, model or answer changed after this test started;"
                    " the results cannot be mixed"
                )
            return run
        folder.mkdir(parents=True, exist_ok=True)
        # A fixed random order, so an early stop does not follow the order of the list.
        order = [item.case_id for item, _ in cases]
        random.Random(header["fingerprint"]).shuffle(order)
        rows = {
            item.case_id: {
                "dataset": item.dataset,
                "kind": item.kind,
                "steps": note.steps,
                "deleted": note.deleted,
                "answer_action": note.answer_action,
                "allowed": note.allowed,
                "answer_start_s": note.answer_start_s,
                "answer_end_s": note.answer_end_s,
                "results": {},
            }
            for item, note in cases
        }
        save_json(folder / "run.json", {**header, "order": order, "cases": rows})
        return cls(folder)

    def save(self) -> None:
        save_json(self.folder / "run.json", self.data)

    def judge(self, item_id: str, judgement: Judgement) -> None:
        self.judgements[item_id] = judgement
        rows = {key: value.model_dump() for key, value in self.judgements.items()}
        save_json(self.folder / "judgements.json", rows)

    def item_id(self, case_id: str, method: str, candidate_id: str) -> str:
        """Says nothing about the method to the person who judges."""
        text = f"{self.data['fingerprint']}|{case_id}|{method}|{candidate_id}"
        return hashlib.sha256(text.encode()).hexdigest()[:16]

    def questions(self) -> list[dict]:
        """Every question in an order that mixes cases and methods."""
        found = []
        for case_id, case in self.data["cases"].items():
            for method, result in case["results"].items():
                if result["status"] not in ANSWERED:
                    continue
                times = {o["observation_id"]: o for o in result["observations"]}
                for candidate in result["candidates"]:
                    seen = times.get(candidate["observation_id"])
                    found.append(
                        {
                            "item_id": self.item_id(case_id, method, candidate["candidate_id"]),
                            "case_id": case_id,
                            "question": candidate["question"],
                            "object": candidate["object"],
                            "action": candidate["action"],
                            "time": seen and [seen["start_ms"] / 1000, seen["end_ms"] / 1000],
                        }
                    )
        return sorted(found, key=lambda q: q["item_id"])

    def tallies(self, dataset: str | None = None) -> dict[str, Tally]:
        counts = {}
        for method in METHODS:
            rows = []
            for case_id, case in self.data["cases"].items():
                result = case["results"].get(method)
                if result is None or dataset not in (None, case["dataset"]):
                    continue
                ids = [
                    self.item_id(case_id, method, c["candidate_id"]) for c in result["candidates"]
                ]
                rows.append(
                    {
                        "kind": case["kind"],
                        "status": result["status"],
                        "needs_time": method != "text_only",
                        "judgements": [self.judgements.get(i) for i in ids],
                    }
                )
            counts[method] = tally(rows)
        return counts

    def decision(self) -> tuple[str, str]:
        if self.data["mock"]:
            return "미측정", "this is a MOCK run"
        return decide(self.tallies(), 1 if self.data["set"] == "A" else 2)


def run_cases(
    client: NebiusClient,
    bench: Bench,
    run: BenchRun,
    cases: list[tuple[Item, Annotation]],
    limit: int | None = None,
) -> int:
    """Ask for the answers that are still missing. Returns the number of cases worked on."""
    by_id = {item.case_id: (item, note) for item, note in cases}
    worked = 0
    ffmpeg = client.settings.ffmpeg_path
    for case_id in run.data["order"]:
        results = run.data["cases"][case_id]["results"]
        todo = [m for m in METHODS if results.get(m, {}).get("status") not in ANSWERED]
        if not todo:
            continue
        if limit is not None and worked >= limit:
            break
        worked += 1
        item, note = by_id[case_id]
        clip, manual = bench.clip(item), note.manual()
        duration_s = inspect(clip, ffmpeg).duration_s
        if run.data["media"] == "video":
            media = video_parts(clip)
        else:
            with TemporaryDirectory(ignore_cleanup_errors=True) as folder:
                media = frame_parts(clip, Path(folder), ffmpeg=ffmpeg)
        for method in todo:
            result: EngineResult
            if method == "text_only":
                result = text_only.run_text_only(client, manual)
            elif method == "S":
                result = single.run_single(client, media, duration_s, manual)
            else:
                result = independent.run_independent(client, clip, media, duration_s, manual)
            row = {**result.model_dump(), "cost_usd": result.cost_usd}
            # Failed tries stay on record with their calls and cost.
            earlier = results.get(method)
            tries = earlier["earlier_tries"] if earlier else []
            if earlier:
                kept = {k: earlier[k] for k in ("status", "calls", "cost_usd")}
                tries = [*tries, kept]
            results[method] = {**row, "earlier_tries": tries}
            run.save()
            if result.status == "over_budget":
                return worked
    return worked


def run_folder(set_name: SetName, mock: bool = False) -> Path:
    return RESULTS / (f"{set_name}-MOCK" if mock else set_name)
