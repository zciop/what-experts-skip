"""Summarize result files. Usage: python -m wes_evals.summary [results.jsonl]

Each line is one scored case: {"method": "S", "mock": false, "grounded_hit": true}
"""

import json
import sys
from collections.abc import Iterable
from pathlib import Path

NOT_MEASURED = "미측정"
METHODS = ("text_only", "S", "D")


def summarize(records: Iterable[dict]) -> dict[str, dict]:
    """Count real results per method. Mock results are counted apart and never scored."""
    totals = {m: {"measured": 0, "mock_excluded": 0, "grounded_hits": 0} for m in METHODS}
    for record in records:
        for field in ("mock", "grounded_hit"):
            if not isinstance(record.get(field), bool):
                raise ValueError(f"{field} must be true or false")
        if record.get("method") not in totals:
            raise ValueError(f"method must be one of {', '.join(METHODS)}")
        row = totals[record["method"]]
        if record["mock"]:
            row["mock_excluded"] += 1
        else:
            row["measured"] += 1
            row["grounded_hits"] += record["grounded_hit"]
    for row in totals.values():
        if row["measured"] == 0:
            row["grounded_hits"] = NOT_MEASURED
    return totals


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    records = []
    if len(sys.argv) > 1:
        lines = Path(sys.argv[1]).read_text(encoding="utf-8").splitlines()
        records = [json.loads(line) for line in lines if line.strip()]
    print(json.dumps(summarize(records), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
