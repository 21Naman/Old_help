"""Emergency phone calls: primary first, backup only if nobody picked up. No real calls here."""

import pytest

from agents import orchestrator
from notify import phone_call


spoken: list = []


@pytest.fixture
def phones(monkeypatch):
    for name, value in {"TWILIO_ACCOUNT_SID": "ACtest", "TWILIO_AUTH_TOKEN": "t", "TWILIO_FROM_NUMBER": "+10000000000",
                        "CALL_PRIMARY_NUMBER": "+911111111111", "CALL_SECONDARY_NUMBER": "+912222222222"}.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(orchestrator, "NAIVE_MODE", False)
    dialled: list[str] = []
    spoken.clear()
    outcome = {"+911111111111": "no_answer", "+912222222222": "answered"}

    async def fake_ring(number, line, language, event):
        dialled.append(number)
        spoken.append((event, line))
        return outcome[number]

    monkeypatch.setattr(phone_call, "ring", fake_ring)
    return dialled, outcome


async def finish():
    import asyncio

    await asyncio.gather(*list(phone_call._tasks))


async def test_backup_is_rung_only_when_the_primary_does_not_pick_up(seeded, repo, pushes, phones):
    dialled, _ = phones
    await orchestrator.on_watch("amma", "help", source="phone")
    await finish()
    assert dialled == ["+911111111111", "+912222222222"]
    events = [e["event"] for e in repo.list_escalations("amma")[0]["timeline"]]
    assert "phone_no_answer" in events and "phone_answered" in events


async def test_primary_picking_up_ends_the_calls(seeded, repo, pushes, phones):
    dialled, outcome = phones
    outcome["+911111111111"] = "answered"
    await orchestrator.on_watch("amma", "help", source="phone")
    await finish()
    assert dialled == ["+911111111111"]


def test_nothing_is_dialled_without_settings(monkeypatch):
    for name in ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_FROM_NUMBER", "CALL_PRIMARY_NUMBER"):
        monkeypatch.delenv(name, raising=False)
    assert phone_call.start_if_emergency("amma", "e", {"kind": "fall"}) is False


def test_the_message_says_who_what_and_where():
    line = phone_call.words("Kamala Sharma", "143 Baker Street", "silent", "en-IN")
    assert "Kamala Sharma has had a fall and is not answering" in line and line.count("143 Baker Street") == 2
    assert phone_call.what_happened({"help_pressed": True}) == "help"
    assert phone_call.what_happened({"peela_outcome": "timeout"}) == "unsure"
    assert phone_call.what_happened({"gate": [{"code": "no_response_after_check_in"}]}) == "silent"


async def test_a_help_press_call_says_help_was_pressed(seeded, repo, pushes, phones):
    repo.put_profile("amma", {**repo.get_profile("amma"), "full_name": "Kamala Sharma", "address": "143 Baker Street", "language": "en-IN"})
    await orchestrator.on_watch("amma", "help", source="phone")
    await finish()
    event, line = spoken[0]
    assert event == "help" and "Kamala Sharma has pressed the Help button" in line and "143 Baker Street" in line


async def test_connect_refusal_falls_back_to_twilio(monkeypatch):
    for name in ("CONNECT_INSTANCE_ID", "CONNECT_CONTACT_FLOW_ID", "CONNECT_SOURCE_NUMBER", "TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_FROM_NUMBER"):
        monkeypatch.setenv(name, "x")
    used = []

    async def refused(number, line):
        used.append("connect")
        return "failed"

    async def twilio(number, twiml, event):
        used.append("twilio")
        return "answered"

    monkeypatch.setattr(phone_call, "_ring_connect", refused)
    monkeypatch.setattr(phone_call, "_ring_twilio", twilio)
    assert await phone_call.ring("+911111111111", "words", "en-IN") == "answered"
    assert used == ["connect", "twilio"]


async def test_a_trial_account_that_refuses_our_words_still_rings(monkeypatch):
    import httpx

    sent = []

    def twilio(request):
        if request.method == "POST":
            body = dict(httpx.QueryParams(request.content.decode()))
            sent.append(body)
            return httpx.Response(400, json={}) if "Twiml" in body else httpx.Response(201, json={"sid": "CA1"})
        return httpx.Response(200, json={"status": "completed"})

    monkeypatch.setenv("TWILIO_ACCOUNT_SID", "ACx")
    monkeypatch.setattr(phone_call, "POLL_S", 0.01)
    monkeypatch.setattr(phone_call, "_client", lambda sid, token: httpx.AsyncClient(transport=httpx.MockTransport(twilio)))
    monkeypatch.setenv("CALL_RING_SECONDS", "1")
    assert await phone_call._ring_twilio("+911111111111", "<Response/>") == "answered"
    assert len(sent) == 2 and sent[1]["Url"] == phone_call.SAMPLE_TWIML_URL and "Twiml" not in sent[1]


def test_the_backup_phone_can_have_its_own_from_number(monkeypatch):
    for name, value in {"TWILIO_FROM_NUMBER": "+1000", "TWILIO_SECONDARY_FROM_NUMBER": "+2000", "CALL_PRIMARY_NUMBER": "+911", "CALL_SECONDARY_NUMBER": "+912"}.items():
        monkeypatch.setenv(name, value)
    assert (phone_call.from_number("+911"), phone_call.from_number("+912")) == ("+1000", "+2000")


async def test_own_message_link_carries_the_event_and_a_bad_link_still_rings(monkeypatch):
    import httpx

    sent = []

    def twilio(request):
        if request.method == "POST":
            body = dict(httpx.QueryParams(request.content.decode()))
            sent.append(body)
            ok = body.get("Url") == phone_call.SAMPLE_TWIML_URL
            return httpx.Response(201, json={"sid": "CA1"}) if ok else httpx.Response(400, json={})
        return httpx.Response(200, json={"status": "completed"})

    monkeypatch.setenv("TWILIO_ACCOUNT_SID", "ACx")
    monkeypatch.setenv("TWILIO_TWIML_URL", "https://handler.twilio.com/twiml/EHtest")
    monkeypatch.setenv("CALL_RING_SECONDS", "1")
    monkeypatch.setattr(phone_call, "POLL_S", 0.01)
    monkeypatch.setattr(phone_call, "_client", lambda sid, token: httpx.AsyncClient(transport=httpx.MockTransport(twilio)))
    assert await phone_call._ring_twilio("+911111111111", "<Response/>", "silent") == "answered"
    own = httpx.URL(sent[1]["Url"])
    assert own.params["What"] == phone_call.WHAT["silent"][0] and set(sent[1]) == {"To", "From", "Url"}
    assert sent[2]["Url"] == phone_call.SAMPLE_TWIML_URL


def test_the_echo_link_is_off_unless_asked_for_and_carries_the_whole_message(monkeypatch):
    import httpx

    monkeypatch.delenv("TWILIO_TWIML_URL", raising=False)
    monkeypatch.delenv("CALL_MESSAGE_IN_LINK", raising=False)
    twiml = phone_call.script(phone_call.words("Kamala Sharma", "143 Baker Street", "help", "en-IN"), "en-IN")
    assert [s for s, _ in phone_call._message_links(twiml, "help")] == ["sample"]
    monkeypatch.setenv("CALL_MESSAGE_IN_LINK", "1")
    links = phone_call._message_links(twiml, "help")
    assert [s for s, _ in links] == ["echo", "sample"]
    assert httpx.URL(links[0][1]).params["Twiml"] == twiml and len(links[0][1]) < 4000
