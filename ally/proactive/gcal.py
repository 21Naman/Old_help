"""Her children's real Google Calendars, through a service account each child shares theirs with.

Set GOOGLE_SA_KEY_FILE (the account's JSON key, kept outside the repository) and GOOGLE_CALENDARS
("rahul:someone@gmail.com,priya:other@gmail.com"). A child who is not listed, or any Google error,
leaves the caller on the app's own busy hours: nothing here raises.
"""

from __future__ import annotations

import json
import logging
import os
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx
import jwt

from core import clock
from core.log import log

API = "https://www.googleapis.com/calendar/v3"
SCOPE = "https://www.googleapis.com/auth/calendar"
TIMEOUT_S = 8

_token: tuple[str, float] = ("", 0.0)


def calendar_id(member_id: str) -> str | None:
    pairs = (p.split(":", 1) for p in os.getenv("GOOGLE_CALENDARS", "").split(",") if ":" in p)
    found = {member.strip(): calendar.strip() for member, calendar in pairs}.get(member_id)
    return found if found and _key_file() else None


def _key_file() -> Path | None:
    raw = os.getenv("GOOGLE_SA_KEY_FILE", "").strip()
    path = Path(raw).expanduser() if raw else None
    return path if path and path.is_file() else None


async def _call(method: str, url: str, **kwargs: Any) -> httpx.Response:
    global _token
    async with httpx.AsyncClient(timeout=TIMEOUT_S) as client:
        if time.time() > _token[1]:
            key = json.loads(_key_file().read_text(encoding="utf-8"))
            now = int(time.time())
            claims = {"iss": key["client_email"], "scope": SCOPE, "aud": key["token_uri"], "iat": now, "exp": now + 3600}
            res = await client.post(
                key["token_uri"],
                data={"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer", "assertion": jwt.encode(claims, key["private_key"], algorithm="RS256")},
            )
            res.raise_for_status()
            _token = (res.json()["access_token"], now + 3300)
        res = await client.request(method, url, headers={"Authorization": f"Bearer {_token[0]}"}, **kwargs)
    res.raise_for_status()
    return res


async def busy(member_ids: list[str], days: int = 4) -> dict[str, list[tuple[datetime, datetime]]]:
    """Busy periods from now, only for the children whose calendar could actually be read."""
    linked = {m: calendar_id(m) for m in member_ids if calendar_id(m)}
    if not linked:
        return {}
    start = clock.at_local(clock.local_date(), "00:00")
    body = {"timeMin": start.isoformat(), "timeMax": (start + timedelta(days=days)).isoformat(), "items": [{"id": c} for c in linked.values()]}
    try:
        answers = (await _call("POST", f"{API}/freeBusy", json=body)).json()["calendars"]
        out = {}
        for member, calendar in linked.items():
            answer = answers.get(calendar) or {}
            if "busy" not in answer or answer.get("errors"):  # not shared with the service account
                log("calendar_unreadable", logging.WARNING, member=member, errors=answer.get("errors"))
                continue
            out[member] = [(clock.parse_iso(b["start"]), clock.parse_iso(b["end"])) for b in answer["busy"]]
        return out
    except Exception as exc:  # noqa: BLE001 - the call must still be booked
        log("calendar_busy_failed", logging.WARNING, error=type(exc).__name__)
        return {}


async def add(member_id: str, start: datetime, minutes: int, title: str, note: str) -> str | None:
    """The new event's id, or None if it is not in their calendar."""
    calendar = calendar_id(member_id)
    if not calendar:
        return None
    event = {
        "summary": title,
        "description": note,
        "start": {"dateTime": start.isoformat()},
        "end": {"dateTime": (start + timedelta(minutes=minutes)).isoformat()},
        "reminders": {"useDefault": False, "overrides": [{"method": "popup", "minutes": 5}]},
    }
    try:
        return (await _call("POST", f"{API}/calendars/{quote(calendar, safe='')}/events", json=event)).json()["id"]
    except Exception as exc:  # noqa: BLE001
        log("calendar_add_failed", logging.WARNING, member=member_id, error=type(exc).__name__)
        return None


async def remove(member_id: str, event_id: str) -> None:
    calendar = calendar_id(member_id)
    if not calendar:
        return
    try:
        await _call("DELETE", f"{API}/calendars/{quote(calendar, safe='')}/events/{quote(event_id, safe='')}")
    except Exception as exc:  # noqa: BLE001
        log("calendar_remove_failed", logging.WARNING, member=member_id, error=type(exc).__name__)
