"""Silence never looks like safety; a neighbour gets the address only while needed."""

from datetime import timedelta

from agents import orchestrator
from core import clock
from proactive import home


async def test_phone_is_silent_until_heard_and_again_after_a_while(seeded, repo, pushes):
    assert home.phone_status("amma") == {"last_heard": None, "silent": True}
    await orchestrator.on_watch("amma", "heartbeat", source="phone")
    assert home.phone_status("amma")["silent"] is False
    assert not repo.list_alerts("amma")
    clock.set_now(clock.now() + timedelta(minutes=30))
    try:
        assert home.phone_status("amma")["silent"] is True
    finally:
        clock.set_now(None)


async def test_neighbour_gets_the_address_only_when_asked(seeded, repo, pushes, monkeypatch):
    from escalation import service as escalation

    repo.put_profile("amma", {**repo.get_profile("amma"), "address": "143 Baker Street"})
    assert "address" not in home.neighbour_view("amma", "sunita")
    out = await orchestrator.on_watch("amma", "help", source="phone")
    for child in ("rahul", "priya"):
        await escalation.reply("amma", out["escalation_id"], responder=child, decision="decline")
    assert home.neighbour_view("amma", "sunita")["address"] == "143 Baker Street"
