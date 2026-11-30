"""No child can come → the neighbour; her words act directly; a second fall is never swallowed."""

import pytest

from agents import intents, orchestrator
from escalation import service as escalation
from proactive import calls


@pytest.fixture(autouse=True)
def not_naive(monkeypatch):
    monkeypatch.setattr(orchestrator, "NAIVE_MODE", False)


def asked(pushes, member):
    return [p for p in pushes if p["audience"] == member and p.get("type") == "escalation_ask"]


async def test_when_both_children_decline_a_help_press_the_neighbour_is_asked(seeded, repo, pushes):
    out = await orchestrator.on_watch("amma", "help", source="phone")
    for child in ("rahul", "priya"):
        await escalation.reply("amma", out["escalation_id"], responder=child, decision="decline")
    assert asked(pushes, "sunita"), "neighbour was not alerted"
    assert repo.list_escalations("amma")[0]["status"] == "asking_neighbour"


async def test_spoken_yes_answers_the_neighbour_question(seeded, repo, pushes):
    # Not critical: she is asked first, and her spoken yes must really call the neighbour.
    alert = {"id": "a1", "created_at": "2026-11-29T05:00:00Z", "kind": "no_wake", "status": "escalating", "tier": 2}
    repo.put_alert("amma", alert)
    esc = await escalation.start("amma", alert, "high")
    for child in ("rahul", "priya"):
        await escalation.reply("amma", esc["id"], responder=child, decision="decline")
    assert repo.list_escalations("amma")[0]["status"] == "asking_parent"
    out = await orchestrator.on_parent_turn("amma", "हाँ बुला दो", source="voice")
    assert asked(pushes, "sunita") and out["say"]


async def test_a_second_fall_after_the_first_is_closed_is_not_ignored(seeded, repo, pushes):
    await orchestrator.on_watch("amma", "help", source="phone")
    await orchestrator.on_watch("amma", "im_okay", source="phone")
    import core.clock as clock
    from datetime import timedelta

    clock.set_now(clock.now() + timedelta(seconds=40))
    try:
        out = await orchestrator.on_watch("amma", "fall", source="phone")
    finally:
        clock.set_now(None)
    assert out.get("asked_parent") is True


async def test_wanting_to_talk_is_recorded_and_scheduled(seeded, repo, pushes):
    item = await calls.request("amma", "priya", None)
    assert calls.listing("amma")[0]["status"] == "requested"
    await calls.schedule("amma", item["id"], "priya", "23:59")
    assert calls.listing("amma")[0]["scheduled_for"] == "23:59"
    assert any(p["audience"] == "parent" for p in pushes)


def test_yes_and_no_are_told_apart():
    assert intents.yes_no("Yes, yes, yes") == "yes"
    assert intents.yes_no("नहीं, मत बुलाओ") == "no"
    assert intents.yes_no("what time is it") is None
