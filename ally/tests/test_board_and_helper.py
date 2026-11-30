"""Projector board (switches, timeline) and the neighbour-consent voice tool (bible v5 §17a, L6)."""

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
    monkeypatch.setattr(orchestrator, "NAIVE_MODE", False)
    monkeypatch.setattr(orchestrator, "AI_OFF", False)
    return TestClient(app_module.app)


FAM = {"x-dev-member": "rahul"}


def test_board_page_is_served(client):
    assert "Replay last fall" in client.get("/suraksha/board").text


def test_switches_flip_naive_and_ai_off(client):
    out = client.post("/suraksha/demo/switches", json={"naive": True, "ai_off": True}, headers=FAM).json()
    assert out == {"naive_mode": True, "ai_off": True}
    assert orchestrator.NAIVE_MODE and orchestrator.AI_OFF
    live = client.get("/suraksha/live", headers=FAM).json()
    assert live["naive_mode"] and live["ai_off"]
    assert client.post("/suraksha/demo/switches", json={"naive": False}, headers={"x-dev-member": "parent"}).status_code == 403


async def test_ai_off_still_runs_the_vote_from_keywords(client, repo, monkeypatch):
    async def boom(*a, **k):
        raise AssertionError("model must not be called with AI off")

    monkeypatch.setattr(companion, "respond", boom)
    orchestrator.AI_OFF = True
    await orchestrator.on_watch("amma", "fall")
    out = await orchestrator.on_parent_turn("amma", "haan theek hoon", source="voice", duration_sec=1.0)
    assert out["fall_tier"] == "PEELA" and out["say"]
    out2_alert = next(a for a in repo.list_alerts("amma") if a["kind"] == "fall")
    assert out2_alert["votes"]["words"] == "up"


async def test_model_outage_after_a_fall_falls_back_to_rules(client, repo, monkeypatch, sfn):
    async def down(*a, **k):
        raise RuntimeError("provider down")

    async def no_judge(**k):
        return None

    monkeypatch.setattr(companion, "respond", down)
    monkeypatch.setattr(orchestrator, "_judge_or_none", no_judge)
    await orchestrator.on_watch("amma", "fall")
    out = await orchestrator.on_parent_turn("amma", "theek hoon bas thoda dard hai", source="voice", duration_sec=2.5)
    assert out["escalated"] and sfn.started  # pain words: rules mark her unwell, family is called


async def test_timeline_lists_the_fall_story_in_order(client, monkeypatch):
    async def fake_respond(parent_id, text, *, investigating, source):
        return CompanionReply(say="अच्छा।", language="hi-IN", parent_says_okay=True), companion.RunEffects(), type("G", (), {"denied_tools": []})()

    monkeypatch.setattr(companion, "respond", fake_respond)
    await orchestrator.on_watch("amma", "fall")
    await orchestrator.on_parent_turn("amma", "theek hoon", source="voice", duration_sec=1.0)
    tl = client.get("/suraksha/demo/timeline", headers=FAM).json()
    lanes = [i["lane"] for i in tl["items"]]
    assert tl["fall"]["fall_tier"] == "PEELA"
    assert lanes[0] == "watch" and "amma" in lanes and "ally" in lanes and "message" in lanes
    assert [i["at"] for i in tl["items"]] == sorted(i["at"] for i in tl["items"])


# ---- "gir jaaun toh Sunita ko pehle bulana" ------------------------------------------------


class Ctx:
    def __init__(self, effects):
        self.invocation_state = {"parent_id": "amma", "effects": effects}


def run_tool(member_id):
    effects = companion.RunEffects()
    msg = companion.set_fall_helper._tool_func(member_id, tool_context=Ctx(effects))
    return msg, effects


def test_voice_tool_saves_the_neighbour_consent(seeded, repo):
    msg, effects = run_tool("sunita")
    assert msg == "Saved." and effects.fall_helper["id"] == "sunita"
    assert repo.get_profile("amma")["fall_preconsent_neighbour"] == "sunita"
    say = orchestrator._compose_say(CompanionReply(say="x", language="hi-IN"), effects, repo.get_profile("amma"))
    assert "गिरीं" in say


def test_voice_tool_refuses_a_child_and_can_be_turned_off(seeded, repo):
    msg, effects = run_tool("rahul")
    assert "isn't one of her neighbours" in msg and effects.fall_helper is None
    run_tool("sunita")
    msg, effects = run_tool("none")
    assert effects.fall_helper == {} and "fall_preconsent_neighbour" not in repo.get_profile("amma")


def test_tool_is_guarded_and_offered():
    from policy.hook import TOOL_POLICIES

    assert TOOL_POLICIES["set_fall_helper"].action == "set_consent_rule"
    assert companion.set_fall_helper in companion.TOOLS
