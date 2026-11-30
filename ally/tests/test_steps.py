"""Steps from her phone: kept as the day's highest reading, hidden from family by her health rule."""

from agents import orchestrator
from proactive import home


async def test_steps_come_with_the_heartbeat_and_never_go_down(seeded, repo, pushes):
    assert home.steps_today("amma") == {"count": None, "goal": 3000}
    await orchestrator.on_watch("amma", "heartbeat", steps=1200, source="phone")
    await orchestrator.on_watch("amma", "heartbeat", steps=40, source="phone")
    assert home.today_for_family("amma", health_ok=True)["steps"] == {"count": 1200, "goal": 3000}
    assert home.view("amma")["steps"]["count"] == 1200
    assert not repo.list_alerts("amma")


async def test_family_does_not_see_steps_when_health_is_private(seeded, repo, pushes):
    await orchestrator.on_watch("amma", "heartbeat", steps=500, source="phone")
    assert home.today_for_family("amma", health_ok=False)["steps"] is None
