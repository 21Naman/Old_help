"""Tablet fall card and button, family fall fields, overdue re-open, watch/tablet message sharing."""

import importlib
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from agents import companion, orchestrator
from agents.schemas import CompanionReply
from core import clock
from escalation import service as escalation

PARENT = {"x-dev-member": "parent"}


@pytest.fixture
def client(monkeypatch, seeded, repo, pushes):
    monkeypatch.setenv("ALLY_DEV_TOOLS", "1")
    import auth
    import config

    importlib.reload(config)
    importlib.reload(auth)
    import app as app_module

    importlib.reload(app_module)
    monkeypatch.setattr(orchestrator, "NAIVE_MODE", False)

    async def fake_respond(parent_id, text, *, investigating, source):
        return CompanionReply(say="अच्छा।", language="hi-IN", parent_says_okay=True), companion.RunEffects(), type("G", (), {"denied_tools": []})()

    monkeypatch.setattr(companion, "respond", fake_respond)
    return TestClient(app_module.app)


def card(client):
    return client.get("/suraksha/parent/fall", headers=PARENT).json()


async def red():
    await orchestrator.on_watch("amma", "fall")
    await orchestrator.on_parent_turn("amma", "theek hoon bas thoda dard hai", source="voice", duration_sec=2.5)


def esc(repo):
    return repo.list_escalations("amma")[0]


async def test_tablet_okay_button_goes_through_the_vote(client, repo):
    await orchestrator.on_watch("amma", "fall")
    out = client.post("/suraksha/im-okay", headers=PARENT).json()
    assert out["fall_tier"] == "PEELA" and out["resolved"] is False


async def test_first_movement_does_not_close_a_fall(client, repo):
    await orchestrator.on_watch("amma", "fall")
    await orchestrator.on_watch("amma", "first_movement")
    assert repo.open_investigation("amma") is not None


async def test_card_follows_the_fall_from_asking_to_arrived(client, repo):
    assert card(client) == {"active": False}
    await orchestrator.on_watch("amma", "fall")
    assert card(client)["stage"] == "asking"
    await orchestrator.on_parent_turn("amma", "theek hoon bas thoda dard hai", source="voice", duration_sec=2.5)
    assert card(client)["stage"] == "getting_help" and card(client).get("who") is None
    who = esc(repo)["current_contact"]
    await escalation.reply("amma", esc(repo)["id"], responder=who, decision="accept", eta_min=19)
    now = card(client)
    assert now["stage"] == "coming" and now["minutes"] == 19 and now["who"]
    await escalation.reply("amma", esc(repo)["id"], responder=who, decision="arrived")
    assert card(client)["stage"] == "arrived"


async def test_card_says_believed_in_yellow(client, repo):
    await orchestrator.on_watch("amma", "fall")
    await orchestrator.on_parent_turn("amma", "theek hoon", source="voice", duration_sec=1.0)
    assert card(client)["stage"] == "believed" and "मान ली" in card(client)["line"]


def test_card_is_for_her_only(client):
    assert client.get("/suraksha/parent/fall", headers={"x-dev-member": "priya"}).status_code == 403


async def test_dashboard_carries_tier_and_votes(client):
    await orchestrator.on_watch("amma", "fall")
    await orchestrator.on_parent_turn("amma", "theek hoon", source="voice", duration_sec=1.0)
    alert = next(a for a in client.get("/suraksha/dashboard", headers={"x-dev-member": "priya"}).json()["alerts"] if a["kind"] == "fall")
    assert alert["fall_tier"] == "PEELA" and alert["votes"]["words"] == "up" and alert["peela_member"]


async def test_overdue_asks_others_and_the_first_yes_takes_over(client, repo, pushes):
    await red()
    esc_id = esc(repo)["id"]
    first = esc(repo)["current_contact"]
    await escalation.reply("amma", esc_id, responder=first, decision="accept", eta_min=10)
    clock.set_now(clock.now() + timedelta(minutes=26))
    await orchestrator.stay_ticks(clock.now())  # "still coming?"
    assert not esc(repo).get("backup")
    clock.set_now(clock.now() + timedelta(minutes=5))
    await orchestrator.stay_ticks(clock.now())
    backup = esc(repo)["backup"]
    assert backup and first not in backup
    await escalation.reply("amma", esc_id, responder=backup[0], decision="accept", eta_min=8)
    assert esc(repo)["responder"] == backup[0] and esc(repo)["eta_min"] == 8
    done = await escalation.reply("amma", esc_id, responder=first, decision="arrived")  # first one got there
    assert done["status"] == "resolved"


async def test_helper_can_update_their_own_eta(client, repo):
    await red()
    esc_id = esc(repo)["id"]
    first = esc(repo)["current_contact"]
    await escalation.reply("amma", esc_id, responder=first, decision="accept", eta_min=5)
    await escalation.reply("amma", esc_id, responder=first, decision="accept", eta_min=30)
    assert esc(repo)["eta_min"] == 30


async def test_tablet_leaves_status_lines_for_the_watch(client, repo):
    await red()
    client.get("/suraksha/device/pending", headers={"x-ally-device-key": "device-key"})
    await orchestrator.stay_ticks(clock.now())
    tablet = client.get("/suraksha/proactive/pending", headers=PARENT).json()["messages"]
    assert not [m for m in tablet if m["kind"] == "stay"]
    clock.set_now(clock.now() + timedelta(seconds=60))  # watch gone quiet: the tablet takes over
    tablet = client.get("/suraksha/proactive/pending", headers=PARENT).json()["messages"]
    assert [m for m in tablet if m["kind"] == "stay"]
