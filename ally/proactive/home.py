"""Her tablet's home screen (bible v5 §5a): today's status, reminders, family messages and setup.
Everything here is read from the record; nothing is made up for the screen."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from agents import orchestrator
from config import PHONE_SILENT_MIN
from core import clock
from proactive import reminders
from store.repo import get_repo


def _when(reminder: dict[str, Any], hi: bool) -> str:
    if reminder.get("kind") == "after_wake":
        mins = int(reminder.get("offset_minutes") or 0)
        if not mins:
            return "उठने पर" if hi else "On waking"
        return f"उठने के {mins} मिनट बाद" if hi else f"{mins} min after waking"
    daily = ("रोज़ " if hi else "Daily ") if reminder.get("recurrence") == "daily" else ""
    at = reminder.get("time_hhmm") or ""
    due = reminder.get("due_at")
    if due and not daily and clock.local_date(clock.parse_iso(due)) == clock.days_ago(-1):
        daily = "कल " if hi else "Tomorrow "
    return f"{daily}{reminders.spoken_time_hi(at) if hi and at else at}".strip()


def _reminders(parent_id: str, midnight: str, hi: bool) -> list[dict[str, Any]]:
    repo = get_repo()
    every = {r["id"]: r for r in repo.list_reminders(parent_id, status=None)}
    items: list[dict[str, Any]] = []
    fired: set[str] = set()
    # Fired today: waiting for her "done", or already done.
    for msg in repo.messages_since(parent_id, midnight, kind="reminder"):
        rid = str((msg.get("data") or {}).get("reminder_id"))
        if rid in fired or rid not in every:
            continue
        fired.add(rid)
        state = "done" if msg.get("status") == "acknowledged" else "due"
        items.append({"id": rid, "msg_id": msg["id"], "text": every[rid]["text"], "when": clock.hhmm(clock.parse_iso(msg["created_at"])), "state": state})
    for rid, reminder in every.items():
        if rid not in fired and reminder.get("status") == "active":
            items.append({"id": rid, "msg_id": None, "text": reminder["text"], "when": _when(reminder, hi), "state": "upcoming"})
    order = {"due": 0, "upcoming": 1, "done": 2}
    return sorted(items, key=lambda i: order[i["state"]])


def _status(parent_id: str, hi: bool) -> dict[str, str]:
    repo = get_repo()
    card = orchestrator.fall_status(parent_id)
    if card.get("active"):
        tone = {"getting_help": "alert", "no_answer": "alert", "asking": "warn"}.get(card["stage"], "ok")
        return {"tone": tone, "line": card["line"]}
    if repo.active_escalation_id(parent_id):
        return {"tone": "alert", "line": "परिवार से आपका हाल पूछने को कहा है।" if hi else "I've asked your family to check on you."}
    if repo.open_investigation(parent_id):
        return {"tone": "warn", "line": "Suraksha आपका हाल पूछ रही है।" if hi else "Suraksha is checking in with you."}
    return {"tone": "ok", "line": "आज सब ठीक है।" if hi else "All is well today."}


def phone_status(parent_id: str) -> dict[str, Any]:
    """Silence must never look like safety: when was her phone last heard from?"""
    seen = get_repo().phone_seen(parent_id)
    if not seen:
        return {"last_heard": None, "silent": True}
    at = clock.parse_iso(seen)
    return {"last_heard": clock.hhmm(at), "silent": clock.now() - at > timedelta(minutes=PHONE_SILENT_MIN)}


DEFAULT_STEP_GOAL = 3000


def steps_today(parent_id: str) -> dict[str, Any]:
    """Steps against her daily goal. count is None when no device has reported today."""
    repo = get_repo()
    count = repo.get_day(parent_id, clock.local_date()).get("steps")
    goal = int((repo.get_profile(parent_id) or {}).get("step_goal") or DEFAULT_STEP_GOAL)
    return {"count": None if count is None else int(count), "goal": goal}


def today_for_family(parent_id: str, *, health_ok: bool) -> dict[str, Any]:
    """Her day for her children. Reminder texts are health details, so her health rule hides them."""
    repo = get_repo()
    day = repo.get_day(parent_id, clock.local_date())
    last_night = repo.get_day(parent_id, clock.days_ago(1))
    at = lambda value: clock.hhmm(clock.parse_iso(value)) if value else None
    items = _reminders(parent_id, clock.iso(clock.at_local(clock.local_date(), "00:00")), False)
    return {
        "address": (repo.get_profile(parent_id) or {}).get("address"),
        "phone": phone_status(parent_id),
        # Activity is a health detail as well.
        "steps": steps_today(parent_id) if health_ok else None,
        "woke_at": at(day.get("wake_at")),
        "slept_at": at(day.get("sleep_at")),
        "slept_last_night": at(last_night.get("sleep_at")),
        "reminders": [{"text": i["text"], "when": i["when"], "state": i["state"]} for i in items] if health_ok else None,
        # Her regular medicines are health details too, so her health rule hides them.
        "medicines": (repo.get_profile(parent_id) or {}).get("medicines", []) if health_ok else None,
        "taken": sum(1 for i in items if i["state"] == "done"),
        "total": len(items),
    }


def neighbour_view(parent_id: str, member_id: str) -> dict[str, Any]:
    """All a neighbour sees: whether she is needed right now. No routine, health or history."""
    repo = get_repo()
    profile = repo.get_profile(parent_id) or {}
    out: dict[str, Any] = {"state": "none", "name": profile.get("name", "Aunty"), "city": profile.get("city"), "esc_id": None}
    esc_id = repo.active_escalation_id(parent_id)
    esc = repo.get_escalation(parent_id, esc_id) if esc_id else None
    if not esc:
        return out
    # Her address is shared with a neighbour only while they are being asked or are on the way.
    where = {"address": profile.get("address")}
    if esc.get("status") == "accepted" and esc.get("responder") == member_id:
        return {**out, **where, "state": "going", "esc_id": esc_id}
    asked = member_id in (esc.get("backup") or []) if esc.get("status") == "accepted" else (
        esc.get("current_contact") == member_id or member_id in (esc.get("parallel") or [])
    )
    return {**out, **where, "state": "asked", "esc_id": esc_id} if asked else out


def view(parent_id: str) -> dict[str, Any]:
    repo = get_repo()
    profile = repo.get_profile(parent_id) or {}
    hi = profile.get("language") == "hi-IN"
    today = clock.local_date()
    midnight = clock.iso(clock.at_local(today, "00:00"))
    day = repo.get_day(parent_id, today)
    since = clock.iso(clock.now() - timedelta(days=3))
    notes = [
        {"id": m["id"], "from": (m.get("data") or {}).get("from_name") or m.get("title"), "body": m["body"], "at": m["created_at"]}
        for m in repo.messages_since(parent_id, since, kind="family_note")
        if m.get("audience") == "parent"
    ][:5]
    members = repo.list_members(parent_id)
    return {
        "name": profile.get("name_hi" if hi else "name") or profile.get("name", "Aunty"),
        "date": today,
        "status": _status(parent_id, hi),
        "steps": steps_today(parent_id),
        "woke_at": clock.hhmm(clock.parse_iso(day["wake_at"])) if day.get("wake_at") else None,
        "reminders": _reminders(parent_id, midnight, hi),
        "notes": notes,
        "setup": {
            "language": profile.get("language", "hi-IN"),
            "city": profile.get("city"),
            "wake_window": (profile.get("baseline") or {}).get("wake_window"),
            "fall_neighbour": profile.get("fall_preconsent_neighbour"),
            "contacts": [
                {"id": m["id"], "name": m.get("name_hi" if hi else "name") or m.get("name"), "relation": m.get("relation", ""), "role": m.get("role"), "city": m.get("city")}
                for m in members
            ],
        },
    }


def set_fall_neighbour(parent_id: str, member_id: str | None) -> bool:
    """Her permission to call a neighbour together with family after a fall. False if not a neighbour."""
    repo = get_repo()
    profile = repo.get_profile(parent_id) or {}
    if member_id is None:
        profile.pop("fall_preconsent_neighbour", None)
    else:
        if (repo.get_member(parent_id, member_id) or {}).get("role") != "neighbour":
            return False
        profile["fall_preconsent_neighbour"] = member_id
    repo.put_profile(parent_id, profile)
    return True
