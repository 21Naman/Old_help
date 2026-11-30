"""The Help button: she asked, so it is red straight away. A detected fall still asks her first."""

import pytest

from agents import orchestrator


@pytest.fixture(autouse=True)
def not_naive(monkeypatch):
    monkeypatch.setattr(orchestrator, "NAIVE_MODE", False)


def asked(pushes, member):
    return [p for p in pushes if p["audience"] == member]


async def press(kind="help"):
    return await orchestrator.on_watch("amma", kind, source="phone")


async def test_help_is_red_at_once_and_asks_the_child_without_questioning_her(seeded, repo, pushes):
    # Bengaluru like her, and a neighbour she pre-approved for falls.
    repo.put_profile("amma", {**repo.get_profile("amma"), "city": "Bengaluru", "fall_preconsent_neighbour": "sunita"})
    repo.put_member("amma", {**repo.get_member("amma", "priya"), "city": "Bengaluru"})
    out = await press()
    assert out["escalated"] is True and "question" not in out
    alert = repo.list_alerts("amma")[0]
    assert alert["fall_tier"] == "LAAL" and alert["help_pressed"] is True
    assert repo.open_investigation("amma") is None
    assert "pressed Help" in asked(pushes, "priya")[0]["body"]
    # Her advance consent for the neighbour is about falls, not this.
    assert not asked(pushes, "sunita")


async def test_help_while_being_asked_turns_the_same_alert_red(seeded, repo, pushes):
    first = await press("fall")
    out = await press()
    assert out["alert_id"] == first["alert_id"] and out["escalated"] is True
    assert repo.open_investigation("amma") is None


async def test_help_after_she_was_believed_turns_it_red(seeded, repo, pushes):
    first = await press("fall")
    await press("im_okay")
    assert repo.list_alerts("amma")[0]["status"] == "peela"
    out = await press()
    assert out["alert_id"] == first["alert_id"]
    alert = repo.list_alerts("amma")[0]
    assert alert["fall_tier"] == "LAAL" and alert["help_pressed"] is True


async def test_pressing_help_again_does_not_start_a_second_call(seeded, repo, pushes):
    await press()
    assert (await press())["skipped"] == "already_escalating"
    assert len(repo.list_alerts("amma")) == 1
