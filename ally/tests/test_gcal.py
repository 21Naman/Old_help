"""Google is faked at the HTTP level: what we send it, and what happens when it says no."""

import json
from datetime import datetime

import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from proactive import calls, gcal


class Google:
    def __init__(self) -> None:
        self.busy: list[dict] = []
        self.events: dict[str, dict] = {}
        self.deleted: list[str] = []
        self.down = False

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if self.down:
            return httpx.Response(503)
        if path.endswith("/token"):
            return httpx.Response(200, json={"access_token": "t"})
        if path.endswith("/freeBusy"):
            asked = json.loads(request.content)["items"]
            return httpx.Response(200, json={"calendars": {i["id"]: {"busy": self.busy} for i in asked}})
        if request.method == "DELETE":
            self.deleted.append(path.rsplit("/", 1)[-1])
            return httpx.Response(204)
        event_id = f"ev{len(self.events) + 1}"
        self.events[event_id] = json.loads(request.content)
        return httpx.Response(200, json={"id": event_id})


@pytest.fixture
def google(tmp_path, monkeypatch) -> Google:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    path = tmp_path / "key.json"
    path.write_text(json.dumps({"client_email": "bot@x.iam", "private_key": pem, "token_uri": "https://oauth.test/token"}))
    monkeypatch.setenv("GOOGLE_SA_KEY_FILE", str(path))
    monkeypatch.setenv("GOOGLE_CALENDARS", "rahul:rahul@example.com")
    monkeypatch.setattr(gcal, "_token", ("", 0.0))
    fake, real = Google(), httpx.AsyncClient
    monkeypatch.setattr(gcal.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(fake), **kw))
    return fake


async def test_real_busy_time_is_avoided_and_the_event_is_added(seeded, repo, pushes, google):
    google.busy = [{"start": "2026-09-18T10:30:00Z", "end": "2026-09-18T12:00:00Z"}]  # 4:00-5:30 PM in India
    item = await calls.request("amma", "rahul", "evening")
    assert item["scheduled_for"] == "17:30" and item["event_id"] == "ev1"
    assert google.events["ev1"]["start"]["dateTime"] == "2026-09-18T17:30:00+05:30"
    assert "Google Calendar" in pushes[0]["body"]
    assert "कैलेंडर" in calls.confirmation("amma", item, "hi-IN")


async def test_moving_the_call_removes_the_old_event(seeded, repo, pushes, google):
    item = await calls.request("amma", "rahul", "evening")
    moved = await calls.schedule("amma", item["id"], "rahul", "19:00")
    assert google.deleted == ["ev1"] and moved["event_id"] == "ev2"


async def test_google_down_still_books_and_does_not_claim_the_calendar(seeded, repo, pushes, google):
    google.down = True
    item = await calls.request("amma", "rahul", "evening")
    assert item["status"] == "scheduled" and "event_id" not in item
    assert "calendar" not in calls.confirmation("amma", item, "en-IN")
    assert "Google" not in pushes[0]["body"]


async def test_a_child_who_has_not_linked_is_never_sent_to_google(seeded, repo, pushes, google):
    item = await calls.request("amma", "priya", "evening")
    assert item["status"] == "scheduled" and "event_id" not in item and google.events == {}
