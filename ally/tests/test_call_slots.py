from datetime import datetime

import pytest

from agents import orchestrator
from core import clock
from proactive import call_slots, calls


def at(hhmm: str) -> None:
    clock.set_now(datetime.fromisoformat(f"2026-09-18T{hhmm}:00+05:30"))


def busy(repo, member_id: str, hours: list) -> None:
    repo.put_member("amma", {**repo.get_member("amma", member_id), "busy": hours})


@pytest.mark.parametrize(
    "words",
    [
        "sham ko call karne ke liye bola bacchhe ko",
        "Rahul se kaho shaam ko mujhe call kare",
        "बच्चे को शाम को कॉल करने के लिए बोलो",
        "राहुल को बोलना रात में फ़ोन करे",
        "Tell my son to call me in the evening",
        "ask Priya to call tomorrow morning",
    ],
)
def test_asking_for_a_call_is_understood(words):
    assert call_slots.asks_for_call(words) and call_slots.parse_slot(words)


@pytest.mark.parametrize(
    "words",
    [
        "remind me to call Rahul in the evening",
        "shaam ko Rahul ko call karne ki yaad dilana",
        "tell Rahul I'll call him tonight",
        "tell Rahul to call the doctor in the morning",
        "don't call me in the afternoon",
        "शाम को कॉल मत करने को बोलो",
        "good night",
    ],
)
def test_other_sentences_are_not_a_call_request(words):
    assert not call_slots.asks_for_call(words)


def test_first_free_time_inside_the_slot(seeded, repo):
    busy(repo, "rahul", [["14:00", "18:30"]])
    found = call_slots.find("amma", ["rahul"], "evening")
    assert (found["at"], found["day"], found["in_slot"]) == ("18:30", "2026-09-18", True)


def test_the_child_who_is_free_is_chosen(seeded, repo):
    busy(repo, "rahul", [["16:00", "20:00"]])
    assert call_slots.find("amma", ["rahul", "priya"], "evening")["member"] == "priya"


def test_a_full_slot_gets_the_nearest_time(seeded, repo):
    busy(repo, "rahul", [["15:45", "20:30"]])
    found = call_slots.find("amma", ["rahul"], "evening")
    assert (found["at"], found["in_slot"]) == ("15:30", False)


def test_never_while_she_sleeps(seeded, repo):
    busy(repo, "rahul", [["19:00", "23:00"]])  # free again only after she is asleep
    found = call_slots.find("amma", ["rahul"], "night")
    assert (found["day"], found["at"], found["in_slot"]) == ("2026-09-18", "18:45", False)


def test_her_recorded_hours_are_the_limits(seeded, repo):
    for day in ("2026-09-15", "2026-09-16", "2026-09-17"):
        repo.update_day("amma", day, wake_at=clock.iso(clock.at_local(day, "06:00")), sleep_at=clock.iso(clock.at_local(day, "20:30")))
    assert call_slots.awake_hours("amma") == (6 * 60, 20 * 60 + 30)


def test_a_slot_already_over_means_tomorrow(seeded):
    at("20:30")
    found = call_slots.find("amma", ["rahul"], "evening")
    assert (found["day"], found["at"]) == ("2026-09-19", "16:00")


async def test_her_words_book_the_call_and_remind_her(seeded, repo, pushes):
    busy(repo, "rahul", [["16:00", "18:00"]])
    out = await orchestrator.on_parent_turn("amma", "Tell Rahul to call me in the evening", source="text")
    item = calls.listing("amma")[0]
    assert (item["status"], item["by"], item["scheduled_for"]) == ("scheduled", "rahul", "18:00")
    assert "6:00 PM" in out["say"] or "6 बजे" in out["say"]
    assert [r["time_hhmm"] for r in repo.list_reminders("amma")] == ["18:00"]
    assert [p["audience"] for p in pushes] == ["rahul"]


async def test_changing_the_time_leaves_one_reminder(seeded, repo, pushes):
    item = await calls.request("amma", "rahul", "evening")
    await calls.request("amma", "rahul", "tonight")
    assert len(calls.listing("amma")) == 1 and len(repo.list_reminders("amma")) == 1
    await calls.schedule("amma", item["id"], "rahul", "21:00")
    assert [r["time_hhmm"] for r in repo.list_reminders("amma")] == ["21:00"]
    calls.finish("amma", item["id"])
    assert repo.list_reminders("amma") == []


async def test_without_a_time_of_day_the_child_still_chooses(seeded, repo, pushes):
    item = await calls.request("amma", None, None)
    assert item["status"] == "requested" and repo.list_reminders("amma") == []
