"""Models are given her local time, not UTC: 01:30Z is 07:00 in India."""

from core import clock


def test_stored_utc_times_become_her_clock_time():
    row = {"date": "2026-11-28", "wake_at": "2026-11-28T01:30:00Z", "checkin_at": None, "reminders_done": 2}
    assert clock.local_times(row) == {"date": "2026-11-28", "wake_at": "07:00", "checkin_at": None, "reminders_done": 2}
