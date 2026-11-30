"""Her tablet's home screen, and the health detail that must not reach a blocked family member."""

from escalation import handoff
from policy import consent
from proactive import channel, home, reminders


def block_priya_health():
    rule = consent.propose_rule("amma", audience="priya", topic="health", except_emergency=True, language="hi-IN", source="voice")
    consent.confirm_rule("amma", rule["id"], True)


def test_health_rule_holds_unless_critical(seeded, repo):
    block_priya_health()
    assert handoff.shares_health("amma", "priya", "medium") is False
    assert handoff.shares_health("amma", "priya", "high") is False
    assert handoff.shares_health("amma", "priya", "critical") is True
    assert handoff.shares_health("amma", "rahul", "medium") is True


async def test_home_lists_reminders_and_family_messages(seeded, repo, pushes):
    spec = reminders.ReminderSpec(text="BP ki goli", kind="after_wake", offset_minutes=30)
    reminders.create("amma", spec, created_by="test")
    await channel.post("amma", audience="parent", kind="family_note", title="A note", body="Call at 7", related_id="n1", data={"from_name": "Priya"})
    view = home.view("amma")
    assert view["status"]["tone"] == "ok"
    assert [(r["text"], r["state"]) for r in view["reminders"]] == [("BP ki goli", "upcoming")]
    assert [(n["from"], n["body"]) for n in view["notes"]] == [("Priya", "Call at 7")]


def test_only_a_neighbour_can_be_given_fall_permission(seeded, repo):
    assert home.set_fall_neighbour("amma", "rahul") is False
    assert home.set_fall_neighbour("amma", "sunita") is True
    assert home.view("amma")["setup"]["fall_neighbour"] == "sunita"
    assert home.set_fall_neighbour("amma", None) is True
    assert home.view("amma")["setup"]["fall_neighbour"] is None


async def test_blocked_child_is_asked_without_the_health_detail(seeded, repo, pushes):
    from escalation import service as escalation

    block_priya_health()
    alert = {"id": "a1", "created_at": "2026-11-29T05:00:00Z", "kind": "unwell", "status": "escalating", "tier": 2,
             "judgment": {"reasons": ["Amma reported severe knee pain today."], "severity": "medium"}}
    repo.put_alert("amma", alert)
    esc = await escalation.start("amma", alert, "medium")
    await escalation.reply("amma", esc["id"], responder="rahul", decision="decline")
    bodies = {p["audience"]: p["body"] for p in pushes if "need you" in p.get("body", "")}
    assert "knee" in bodies["rahul"]
    assert "knee" not in bodies["priya"]


async def test_neighbour_sees_nothing_until_she_is_needed(seeded, repo, pushes):
    from agents import orchestrator

    assert home.neighbour_view("amma", "sunita")["state"] == "none"
    repo.put_profile("amma", {**repo.get_profile("amma"), "fall_preconsent_neighbour": "sunita"})
    await orchestrator.on_watch("amma", "fall")
    assert home.neighbour_view("amma", "sunita")["state"] == "none"  # still only asking her
