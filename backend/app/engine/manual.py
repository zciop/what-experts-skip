import re

from app.engine.models import Step


def split_steps(manual: str) -> list[Step]:
    """One step per line. Leading numbers and bullets are removed, the words are kept."""
    texts = (re.sub(r"^\s*(?:\d+[.)]|[-*•])\s+", "", line).strip() for line in manual.splitlines())
    return [Step(step_id=f"s{n}", text=t) for n, t in enumerate(filter(None, texts), 1)]
