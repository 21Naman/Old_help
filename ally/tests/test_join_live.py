"""Demo /join page and the live board a helper sees (bible v5 §17a: judge-as-Priya)."""

import importlib

import pytest
from fastapi.testclient import TestClient

from agents import companion, orchestrator
from agents.schemas import CompanionReply


@pytest.fixture
def client(monkeypatch, seeded, repo, pushes, sfn):
    monkeypatch.setenv("ALLY_DEV_TOOLS", "1")
    monkeypatch.setenv("SURAKSHA_DEMO_JOIN_CODE", "chai")
    import auth
    import config

    importlib.reload(config)
    importlib.reload(auth)
    import app as app_module

    importlib.reload(app_module)

    async def fake_respond(parent_id, text, *, investigating, source):
        reply = CompanionReply(say="अच्छा।", language="hi-IN", parent_says_okay=True)
        return reply, companion.RunEffects(), type("G", (), {"denied_tools": []})()

    monkeypatch.setattr(companion, "respond", fake_respond)
    return TestClient(app_module.app)


def test_join_page_is_served(client):
    res = client.get("/suraksha/join")
    assert res.status_code == 200 and "Join as Priya" in res.text


def test_wrong_code_is_refused_and_right_code_signs_in_as_priya(client):
    assert client.post("/suraksha/demo/join", json={"code": "nope"}).status_code == 403
    out = client.post("/suraksha/demo/join", json={"code": "chai"}).json()
    assert out["member_id"] == "priya" and out["token"]
    live = client.get("/suraksha/live", headers={"authorization": f"Bearer {out['token']}"})
    assert live.status_code == 200 and live.json()["me"] == "priya" and live.json()["fall"] is None


def test_live_needs_family(client):
    assert client.get("/suraksha/live").status_code == 401
    assert client.get("/suraksha/live", headers={"x-dev-member": "parent"}).status_code == 403


async def test_live_shows_peela_with_votes(client, repo):
    await orchestrator.on_watch("amma", "fall")
    await orchestrator.on_parent_turn("amma", "theek hoon", source="voice", duration_sec=1.0)
    member = repo.get_alert("amma", next(a["id"] for a in repo.list_alerts("amma") if a["kind"] == "fall"))["peela_member"]
    live = client.get("/suraksha/live", headers={"x-dev-member": member}).json()
    assert live["fall"]["tier"] == "PEELA" and live["fall"]["status"] == "peela"
    assert live["fall"]["peela_member"] == member and live["fall"]["votes"]["height"] == "abstain"


async def test_live_shows_red_escalation_and_flags(client, repo):
    await orchestrator.on_watch("amma", "fall")
    await orchestrator.on_parent_turn("amma", "theek hoon bas thoda dard hai", source="voice", duration_sec=2.5)
    live = client.get("/suraksha/live", headers={"x-dev-member": "priya"}).json()
    assert live["fall"]["tier"] == "LAAL" and "pain_words" in live["fall"]["flags"]
    assert live["escalation"]["id"] and live["escalation"]["status"]
