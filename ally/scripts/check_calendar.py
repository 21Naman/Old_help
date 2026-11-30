"""Check the Google Calendar set-up: read each linked child's busy time, then add and remove a test event.

    python scripts/check_calendar.py
"""

from __future__ import annotations

import asyncio
import os
import sys
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config  # noqa: E402,F401  (loads .env)
from core import clock  # noqa: E402
from proactive import gcal  # noqa: E402


async def main() -> int:
    members = [p.split(":")[0].strip() for p in os.getenv("GOOGLE_CALENDARS", "").split(",") if ":" in p]
    if not members or not any(gcal.calendar_id(m) for m in members):
        print("Not set up: GOOGLE_SA_KEY_FILE must point to the key file and GOOGLE_CALENDARS must list member:calendar-id.")
        return 1
    ok = True
    read = await gcal.busy(members)
    for member in members:
        if member not in read:
            print(f"{member}: could not read the calendar. Is it shared with the service account, and the Calendar API on?")
            ok = False
            continue
        print(f"{member}: read OK, {len(read[member])} busy periods in the next 4 days")
        event = await gcal.add(member, clock.now() + timedelta(hours=1), 15, "Suraksha test", "Safe to delete.")
        if not event:
            print(f"{member}: could not add an event. Share with 'Make changes to events'.")
            ok = False
            continue
        await gcal.remove(member, event)
        print(f"{member}: added and removed a test event OK")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
