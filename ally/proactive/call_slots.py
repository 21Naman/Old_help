"""Fitting her "call me in the evening" into a child's day, inside the hours she is awake."""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any

from core import clock
from store.repo import get_repo

SLOTS = {"morning": ("08:00", "12:00"), "afternoon": ("12:00", "16:00"), "evening": ("16:00", "20:00"), "night": ("20:00", "22:00")}
SLOT_HI = {"morning": "सुबह", "afternoon": "दोपहर", "evening": "शाम", "night": "रात"}
CALL_MIN = 15  # length of the call, and the step between times tried
NOTICE_MIN = 15  # a child needs at least this long to see it
DEFAULT_WAKE = "07:00"
DEFAULT_SLEEP = "21:30"

_SLOT_WORDS = {
    "morning": r"\bmorning\b|\bsubah?a?\b|\bsavere\b|सुबह|सवेरे",
    "afternoon": r"\bafternoon\b|\bdo?pah[ae]r\b|\bdophar\b|दोपहर",
    "evening": r"\bevening\b|\bsh?aa?m\b|शाम",
    "night": r"\btonight\b|\bnight\b|\braat\b|रात",
}
_TOMORROW = re.compile(r"\btomorrow\b|\bkal\b|(?<![ऀ-ॿ])कल(?![ऀ-ॿ])", re.I)

# Someone is to call HER.
_ASKS = re.compile(
    r"\b(?:call|phone|ring) me\b"
    r"|\b(?:ask|tell)\b[^.?!]*?\bto (?:call|phone|ring)\b(?! (?:the|a|an|him|her|them)\b)"
    r"|\b(?:call|phone|fone) (?:karne (?:ke liye|ko|ka)|kare|karein|karen)\b.*\b(?:bol\w*|keh\w*|kah\w*)\b"
    r"|\b(?:bol\w*|keh\w*|kah\w*)\b.*\b(?:call|phone|fone) (?:kare|karein|karen|karo)\b"
    r"|\bmujhe\b.*\b(?:call|phone|fone) (?:kare|karein|karen|karo|kar)\b"
    r"|(?:कॉल|काल|फोन|फ़ोन)\s*(?:करने|करे|करें).*(?:बोल|कह)"
    r"|(?:बोल|कह).*(?:कॉल|काल|फोन|फ़ोन)\s*कर"
    r"|मुझे.*(?:कॉल|काल|फोन|फ़ोन)\s*कर",
    re.I,
)
# A reminder, her own plan to call, or a "no": not a request for a call.
_NOT_ASKING = re.compile(
    r"\bremind\w*|\byaad\b|याद|\bi(?:'ll| will| am going to) (?:call|phone|ring)\b|\bkarungi\b|\bkaroongi\b|करूँगी|करूंगी"
    r"|\bdon'?t\b|\bdo not\b|\bmat\b|\bnahin?\b|(?<![ऀ-ॿ])(?:मत|नहीं|नही)(?![ऀ-ॿ])",
    re.I,
)


def parse_slot(text: str | None) -> str | None:
    return next((slot for slot, words in _SLOT_WORDS.items() if re.search(words, text or "", re.I)), None)


def says_tomorrow(text: str | None) -> bool:
    return bool(_TOMORROW.search(text or ""))


def asks_for_call(text: str) -> bool:
    return bool(_ASKS.search(text)) and not _NOT_ASKING.search(text)


def named_child(text: str, children: list[dict[str, Any]]) -> str | None:
    """The child she means, by name or by "beta"/"beti". None for "the children"."""
    low = text.lower()
    for child in children:
        if str(child.get("name", "")).lower() in low or (child.get("name_hi") and child["name_hi"] in text):
            return child["id"]
    for relation, words in (("son", r"\bson\b|\bbeta\b|\bbete\b|बेटा|बेटे"), ("daughter", r"\bdaughter\b|\bbeti\b|बेटी")):
        if re.search(words, low):
            found = [c for c in children if c.get("relation") == relation]
            if len(found) == 1:
                return found[0]["id"]
    return None


def _minutes(hhmm: str) -> int:
    hour, minute = (int(x) for x in hhmm.split(":"))
    return hour * 60 + minute


def _usual(values: list[int], fallback: int) -> int:
    return sorted(values)[len(values) // 2] if len(values) >= 3 else fallback


def awake_hours(parent_id: str) -> tuple[int, int]:
    """Her usual wake and sleep time in minutes from midnight: the middle value of the last two weeks,
    or what is set in her profile when there are too few days on record."""
    repo = get_repo()
    profile = repo.get_profile(parent_id) or {}
    window = (profile.get("baseline") or {}).get("wake_window") or [DEFAULT_WAKE, DEFAULT_WAKE]
    days = repo.list_days(parent_id, clock.days_ago(14), clock.days_ago(1))
    clocked = lambda field, low, high: [
        m for d in days if d.get(field) for m in [_minutes(clock.hhmm(clock.parse_iso(d[field])))] if low <= m <= high
    ]
    wake = _usual(clocked("wake_at", 4 * 60, 11 * 60), _minutes(window[-1]))
    sleep = _usual(clocked("sleep_at", 19 * 60, 24 * 60 - 1), _minutes(profile.get("usual_sleep") or DEFAULT_SLEEP))
    return wake, sleep


def busy(parent_id: str, member_id: str, day: str, synced: dict[str, list] | None = None) -> list[tuple[int, int]]:
    """The child's busy hours that day: from their Google Calendar when it was read, else the app's
    sample hours (the same every day)."""
    if synced and member_id in synced:
        start = clock.at_local(day, "00:00")
        spans = ((int((a - start).total_seconds() // 60), int((b - start).total_seconds() // 60)) for a, b in synced[member_id])
        return [(max(a, 0), min(b, 24 * 60)) for a, b in spans if b > 0 and a < 24 * 60]
    member = get_repo().get_member(parent_id, member_id) or {}
    return [(_minutes(a), _minutes(b)) for a, b in member.get("busy", [])]


def _free(start: int, taken: list[tuple[int, int]]) -> bool:
    return all(start + CALL_MIN <= a or start >= b for a, b in taken)


def find(
    parent_id: str,
    member_ids: list[str],
    slot: str,
    *,
    tomorrow: bool = False,
    now: datetime | None = None,
    synced: dict[str, list] | None = None,
) -> dict[str, Any] | None:
    """The best time for a call: inside the slot if any child is free then, else the closest free
    time to it that day; the next day when today has nothing left. Never while she is asleep."""
    now = now or clock.now()
    wake, sleep = awake_hours(parent_id)
    slot_start, slot_end = (_minutes(x) for x in SLOTS[slot])
    first_day = 1 if tomorrow or now.hour * 60 + now.minute >= min(slot_end, sleep) else 0
    for offset in range(first_day, first_day + 3):
        day = clock.local_date(now + timedelta(days=offset))
        earliest = wake
        if offset == 0:
            earliest = max(wake, now.hour * 60 + now.minute + NOTICE_MIN)
        step_from = -(-earliest // CALL_MIN) * CALL_MIN
        options = []
        for order, member_id in enumerate(member_ids):
            taken = busy(parent_id, member_id, day, synced)
            for start in range(step_from, sleep - CALL_MIN + 1, CALL_MIN):
                if not _free(start, taken):
                    continue
                # 0 inside the slot, else how far outside it
                away = max(slot_start - start, start + CALL_MIN - slot_end, 0)
                options.append((away, order, start, member_id))
        if options:
            away, _, start, member_id = min(options)
            return {"member": member_id, "day": day, "at": f"{start // 60:02d}:{start % 60:02d}", "in_slot": away == 0}
    return None
