"""Names render in the script of the language being spoken."""

from __future__ import annotations

from typing import Any


def display(person: dict[str, Any] | None, language: str, fallback: str = "") -> str:
    if not person:
        return fallback
    if language == "hi-IN" and person.get("name_hi"):
        return str(person["name_hi"])
    return str(person.get("name") or fallback)


_FEMININE = ("daughter", "daughter-in-law", "sister", "wife", "mother")


def coming_hi(member: dict[str, Any] | None, *, arrived: bool = False) -> str:
    """Hindi verb ending for "is coming" / "has arrived". A neighbour or unknown relation stays respectful plural."""
    if str((member or {}).get("relation", "")).lower() in _FEMININE:
        return "आ गई हैं" if arrived else "आ रही हैं"
    return "आ गए हैं" if arrived else "आ रहे हैं"
