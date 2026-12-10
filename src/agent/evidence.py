"""Deterministic answer checks (L6)."""

import re


def validate_citations(answer: str, sources: list[dict]) -> int:
    """D-L2: return the number of ``[n]`` references with no matching source."""
    valid = {source.get("citation") for source in sources}
    used = {int(match) for match in re.findall(r"\[(\d{1,3})\]", answer or "")}
    return len(used - valid)
