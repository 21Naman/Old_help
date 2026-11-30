"""She wants to talk to someone. If she says when ("in the evening") it is booked into a child's free
time; otherwise her children see the wish and pick a time."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from core import clock
from core.ids import new_id
from core.names import display
from proactive import call_slots, channel, gcal, reminders
from store.repo import get_repo

_PREFIX = "CALLREQ#"


def _save(parent_id: str, item: dict[str, Any]) -> None:
    get_repo()._put(parent_id, f"{_PREFIX}{item['id']}", item)


def listing(parent_id: str) -> list[dict[str, Any]]:
    """Open requests, newest first, from the last two days."""
    since = clock.iso(clock.now() - timedelta(days=2))
    rows = get_repo()._query_prefix(parent_id, _PREFIX, newest_first=True, limit=10)
    return [r for r in rows if r.get("status") != "done" and r.get("created_at", "") >= since]


async def request(parent_id: str, member_id: str | None, when: str | None) -> dict[str, Any]:
    """Record that she wants a call. One open request at a time; saying it again updates it."""
    repo = get_repo()
    member = repo.get_member(parent_id, member_id or "") if member_id else None
    open_one = next(iter(listing(parent_id)), None)
    item = open_one or {"id": new_id(), "created_at": clock.iso(clock.now()), "status": "requested"}
    words = (when or "").strip()
    slot = call_slots.parse_slot(words)
    children = [m for m in repo.list_members(parent_id) if m.get("role") == "child"]
    if member:
        children = [c for c in children if c["id"] == member["id"]]
    _cancel_reminder(parent_id, item)
    await _drop_event(item)  # first, so her old booking does not count as the child being busy
    for key in ("scheduled_for", "day", "by", "slot", "in_slot"):
        item.pop(key, None)
    item.update(status="requested", member=member["id"] if member else None, when=words[:60] or None)
    name = (repo.get_profile(parent_id) or {}).get("name", "Aunty")

    found = None
    if slot:
        ids = [c["id"] for c in children]
        found = call_slots.find(parent_id, ids, slot, tomorrow=call_slots.says_tomorrow(words), synced=await gcal.busy(ids))
    if found:
        item.update(status="scheduled", scheduled_for=found["at"], day=found["day"], by=found["member"], slot=slot, in_slot=found["in_slot"])
        _remind(parent_id, item)
        await _add_event(parent_id, item)
        _save(parent_id, item)
        asked = f"this {slot}" if slot != "night" else "tonight"
        if call_slots.says_tomorrow(words):
            asked = f"tomorrow {slot}"
        booked = f"{_day_words(found['day'])} at {_clock12(found['at'])}"
        body = f"{name} asked you to call {asked}. Booked {booked}."
        if not found["in_slot"]:
            body = f"{name} asked you to call {asked}. You are busy then, so it is booked {booked}."
        if item.get("event_id"):
            body += " It is in your Google Calendar."
        await channel.post(parent_id, audience=found["member"], kind="family_update", title=f"Call {name}", body=body,
                           related_id=f"callreq#{item['id']}#{found['day']}#{found['at']}", data={"call_id": item["id"]})
        return item

    _save(parent_id, item)
    for child in children:
        await channel.post(
            parent_id,
            audience=child["id"],
            kind="family_update",
            title=f"{name} wants to talk",
            body=f"{name} wants to talk to you" + (f" ({item['when']})." if item["when"] else "."),
            related_id=f"callreq#{item['id']}#{child['id']}#{item.get('when')}",
            data={"call_id": item["id"]},
        )
    return item


def _day_words(day: str) -> str:
    if day == clock.local_date():
        return "today"
    return "tomorrow" if day == clock.days_ago(-1) else day


def _clock12(hhmm: str) -> str:
    hour, minute = (int(x) for x in hhmm.split(":"))
    return f"{hour % 12 or 12}:{minute:02d} {'AM' if hour < 12 else 'PM'}"


def confirmation(parent_id: str, item: dict[str, Any], language: str) -> str:
    """What she hears, built from what was actually saved."""
    hi = language == "hi-IN"
    if item.get("status") != "scheduled":
        return "ठीक है आंटी, मैंने बच्चों को बता दिया। टाइम अभी तय नहीं है।" if hi else "Okay Aunty, I have told your children. No time is fixed yet."
    member = get_repo().get_member(parent_id, item["by"]) or {"name": item["by"]}
    who = display(member, language, item["by"])
    day = _day_words(item["day"])
    slot = item["slot"]
    if hi:
        when = f"{'आज' if day == 'today' else 'कल'} {reminders.spoken_time_hi(item['scheduled_for'])}"
        busy = "" if item["in_slot"] else f"{who} {call_slots.SLOT_HI[slot]} को बिज़ी हैं। "
        if item.get("event_id"):
            return f"ठीक है आंटी। {busy}मैंने {who} के कैलेंडर में {when} का कॉल लिख दिया है।"
        return f"ठीक है आंटी। {busy}मैंने {who} का कॉल {when} पर लगा दिया है।"
    busy = "" if item["in_slot"] else f"{who} is busy in the {slot}. "
    at = _clock12(item["scheduled_for"])
    if item.get("event_id"):
        return f"Okay Aunty. {busy}I have put a call in {who}'s calendar, {day} at {at}."
    return f"Okay Aunty. {busy}I have set a call from {who}, {day} at {at}."


def _remind(parent_id: str, item: dict[str, Any]) -> None:
    """Her reminder for the call, so it shows on her screen and is read out at the time."""
    repo = get_repo()
    hi = (repo.get_profile(parent_id) or {}).get("language") == "hi-IN"
    who = display(repo.get_member(parent_id, item["by"]) or {"name": item["by"]}, "hi-IN" if hi else "en-IN", item["by"])
    on = item.get("day") or clock.local_date()
    day = {clock.local_date(): "today", clock.days_ago(-1): "tomorrow"}.get(on)
    if not day:
        return  # further out than a reminder can be set
    try:
        spec = reminders.ReminderSpec(text=f"{who} का कॉल" if hi else f"Call from {who}", kind="time", time_hhmm=item["scheduled_for"], date=day)
        item["reminder_id"] = reminders.create(parent_id, spec, created_by=f"call:{item['by']}")["id"]
    except ValueError:
        pass  # a time already past today: no reminder


def _cancel_reminder(parent_id: str, item: dict[str, Any]) -> None:
    repo = get_repo()
    reminder_id = item.pop("reminder_id", None)
    old = next((r for r in repo.list_reminders(parent_id) if r["id"] == reminder_id), None)
    if old:
        repo.put_reminder(parent_id, {**old, "status": "cancelled", "due_at": None})


async def _add_event(parent_id: str, item: dict[str, Any]) -> None:
    name = (get_repo().get_profile(parent_id) or {}).get("name", "Aunty")
    event_id = await gcal.add(
        item["by"],
        clock.at_local(item["day"], item["scheduled_for"]),
        call_slots.CALL_MIN,
        f"Call {name}",
        f"{name} asked for a call. Booked by Suraksha.",
    )
    if event_id:
        item.update(event_id=event_id, event_by=item["by"])


async def _drop_event(item: dict[str, Any]) -> None:
    event_id, member = item.pop("event_id", None), item.pop("event_by", None)
    upcoming = item.get("day") and clock.at_local(item["day"], item["scheduled_for"]) > clock.now()
    if event_id and member and upcoming:  # a call whose time has passed stays in their history
        await gcal.remove(member, event_id)


async def schedule(parent_id: str, call_id: str, member_id: str, hhmm: str) -> dict[str, Any] | None:
    """A child picks or changes the time: she is told, and reminded then."""
    repo = get_repo()
    item = next((r for r in listing(parent_id) if r["id"] == call_id), None)
    if not item:
        return None
    _cancel_reminder(parent_id, item)
    await _drop_event(item)
    day = item.get("day") or clock.local_date()
    item.update(status="scheduled", scheduled_for=hhmm, day=max(day, clock.local_date()), by=member_id)
    member = repo.get_member(parent_id, member_id) or {"name": member_id}
    hi = (repo.get_profile(parent_id) or {}).get("language") == "hi-IN"
    who = display(member, "hi-IN" if hi else "en-IN", member_id)
    when = reminders.spoken_time_hi(hhmm) if hi else _clock12(hhmm)
    said = f"{who} आपको {when} कॉल करेंगे।" if hi else f"{who} will call you at {when}."
    await channel.post(parent_id, audience="parent", kind="family_note", title="Call time", body=said,
                       related_id=f"callreq#{call_id}#time#{hhmm}", data={"from": member_id, "from_name": who})
    _remind(parent_id, item)
    await _add_event(parent_id, item)
    _save(parent_id, item)
    return item


def finish(parent_id: str, call_id: str) -> bool:
    item = next((r for r in listing(parent_id) if r["id"] == call_id), None)
    if not item:
        return False
    _cancel_reminder(parent_id, item)
    item["status"] = "done"
    _save(parent_id, item)
    return True
