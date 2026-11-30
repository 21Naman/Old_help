"""A reminder must say what it is for, and "I took it" must really mark it."""

from agents import intents, orchestrator
from core import clock
from proactive import home, reminders


def test_the_reminder_says_what_to_do():
    assert reminders._reminder_text("take Dolo", "en-IN") == "Aunty, it is time. Please take Dolo now."
    # A Hindi task is wrapped in Hindi even when the app is set to English.
    assert "डोलो लेना" in reminders._reminder_text("डोलो लेना", "en-IN")
    assert reminders._reminder_text("डोलो लेना", "en-IN").startswith("आंटी")


def test_taken_words_are_told_apart():
    assert intents.TAKEN.search("मैंने डोलो खा ली") and intents.TAKEN.search("I took my tablet")
    assert intents.NOT_YET.search("मैंने दवा नहीं ली")


async def test_saying_it_was_taken_marks_it_done_for_the_family(seeded, repo, pushes):
    spec = reminders.ReminderSpec(text="take Dolo", kind="after_wake", offset_minutes=0)
    saved = reminders.create("amma", spec, created_by="test")
    repo.put_reminder("amma", {**saved, "due_at": clock.iso(clock.now())})
    await reminders.fire_due(clock.now())
    assert home.today_for_family("amma", health_ok=True)["reminders"][0]["state"] == "due"
    out = await orchestrator.on_parent_turn("amma", "I took my Dolo", source="voice")
    assert "take Dolo" in out["say"]
    today = home.today_for_family("amma", health_ok=True)
    assert today["reminders"][0]["state"] == "done" and today["taken"] == 1
