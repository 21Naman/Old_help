"""Ring real phones in an emergency: the primary contact first, then the backup if nobody picks up.

Two providers. Amazon Connect (as in the earlier AWS build) is tried first when configured; it can
dial India only after AWS allow-lists the country, so Twilio's REST API takes over if Connect is
refused or not set up. Numbers and keys come only from the environment: never in code, in the
database or in full in the logs. With nothing configured, nothing is dialled.
"""

from __future__ import annotations

import asyncio
import os
from typing import Any
from xml.sax.saxutils import escape

import httpx

from core import clock
from core.log import log
from policy.consent import authorize
from store.repo import get_repo

API = "https://api.twilio.com/2010-04-01/Accounts"
FINAL = ("completed", "busy", "no-answer", "failed", "canceled")
POLL_S = 3
SAMPLE_TWIML_URL = "http://demo.twilio.com/docs/voice.xml"
_tasks: set[asyncio.Task[Any]] = set()


def _env(name: str, default: str = "") -> str:
    return (os.getenv(name) or default).strip()


def _twilio_ready() -> bool:
    return all(_env(n) for n in ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_FROM_NUMBER"))


def _connect_ready() -> bool:
    return all(_env(n) for n in ("CONNECT_INSTANCE_ID", "CONNECT_CONTACT_FLOW_ID", "CONNECT_SOURCE_NUMBER"))


def configured() -> bool:
    return bool(_env("CALL_PRIMARY_NUMBER")) and (_connect_ready() or _twilio_ready())


def _masked(number: str) -> str:
    return f"…{number[-3:]}" if number else ""


# What happened, from the alert record. Safety facts only: never what she said or any health detail.
WHAT = {
    "help": ("has pressed the Help button and needs someone now", "ने मदद का बटन दबाया है और उन्हें अभी किसी की ज़रूरत है"),
    "silent": ("has had a fall and is not answering", "गिर गई हैं और जवाब नहीं दे रही हैं"),
    "unsure": ("has had a fall, said she was okay, but nobody has been able to confirm she is safe", "गिर गई थीं, कहा कि ठीक हैं, पर अभी तक कोई पक्का नहीं कर पाया"),
    "fall": ("has had a fall and may be hurt", "गिर गई हैं और उन्हें चोट लगी हो सकती है"),
}


def what_happened(alert: dict[str, Any]) -> str:
    """Which of the four it is: "help", "silent", "unsure" or "fall"."""
    if alert.get("help_pressed"):
        return "help"
    if alert.get("peela_outcome"):
        return "unsure"
    if any(g.get("code") == "no_response_after_check_in" for g in alert.get("gate") or []):
        return "silent"
    return "fall"


def words(person: str, address: str, event: str, language: str) -> str:
    """Who, what happened, and where to go."""
    english, hindi = WHAT[event]
    if language == "hi-IN":
        where = f" उनका पता है: {address}। पता फिर से: {address}।" if address else ""
        return f"यह सुरक्षा की तरफ़ से इमरजेंसी कॉल है। {person} {hindi}।{where} कृपया तुरंत जाइए।"
    where = f" Her address is {address}. I repeat, {address}." if address else ""
    return f"This is an emergency call from Suraksha. {person} {english}.{where} Please go to her now."


def script(line: str, language: str) -> str:
    """The same words as TwiML, said twice."""
    say = f'<Say language="{language}">{escape(line)}</Say>'
    return f"<Response>{say}<Pause length=\"1\"/>{say}</Response>"


ECHO_URL = "https://twimlets.com/echo"


def _message_links(twiml: str, event: str) -> list[tuple[str, str]]:
    links: list[tuple[str, str]] = []
    if own := _env("TWILIO_TWIML_URL"):
        # Our own hosted message holds her name and address; only the kind of event travels in the link.
        links.append(("own", str(httpx.URL(own).copy_merge_params({"What": WHAT[event][0]}))))
    if _env("CALL_MESSAGE_IN_LINK") == "1":
        # Twilio's echo page returns whatever the link carries. The words (name and address included)
        # are then part of a web address that may be logged, so this is for demo details only.
        links.append(("echo", str(httpx.URL(ECHO_URL, params={"Twiml": twiml}))))
    links.append(("sample", SAMPLE_TWIML_URL))
    return links


def from_number(to: str) -> str:
    """A trial pairs each verified phone with its own caller number, so the backup may need another."""
    backup = _env("TWILIO_SECONDARY_FROM_NUMBER")
    return backup if backup and to == _env("CALL_SECONDARY_NUMBER") != _env("CALL_PRIMARY_NUMBER") else _env("TWILIO_FROM_NUMBER")


def _client(sid: str, token: str) -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=20, auth=(sid, token))


async def ring(number: str, line: str, language: str, event: str = "fall") -> str:
    """Place one call and wait. Returns "answered", "no_answer" or "failed"."""
    if _connect_ready():
        result = await _ring_connect(number, line)
        if result != "failed" or not _twilio_ready():
            return result
        log("phone_call_fallback", frm="connect", to="twilio", number=_masked(number))
    return await _ring_twilio(number, script(line, language), event)


def _connect_client() -> Any:
    import boto3

    return boto3.client("connect", region_name=_env("CONNECT_REGION") or _env("AWS_REGION", "us-east-1"))


async def _ring_connect(number: str, line: str) -> str:
    """Amazon Connect: the contact flow plays the `allyScript` attribute. "Connected to system" means
    the call was picked up (voicemail cannot be told apart without campaign traffic)."""
    ring_s = max(15, min(60, int(_env("CALL_RING_SECONDS", "25"))))
    try:
        client = _connect_client()
        made = await asyncio.to_thread(
            client.start_outbound_voice_contact,
            InstanceId=_env("CONNECT_INSTANCE_ID"),
            ContactFlowId=_env("CONNECT_CONTACT_FLOW_ID"),
            SourcePhoneNumber=_env("CONNECT_SOURCE_NUMBER"),
            DestinationPhoneNumber=number,
            RingTimeoutInSeconds=ring_s,
            Attributes={"allyScript": line},
        )
        for _ in range((ring_s + 30) // POLL_S):
            await asyncio.sleep(POLL_S)
            found = await asyncio.to_thread(client.describe_contact, InstanceId=_env("CONNECT_INSTANCE_ID"), ContactId=made["ContactId"])
            contact = found.get("Contact", {})
            if contact.get("ConnectedToSystemTimestamp"):
                return "answered"
            if contact.get("DisconnectTimestamp"):
                return "no_answer"
        return "no_answer"
    except Exception as exc:  # noqa: BLE001 — e.g. DestinationNotAllowed before India is allow-listed
        log("phone_call_error", provider="connect", to=_masked(number), error=type(exc).__name__)
        return "failed"


async def _ring_twilio(number: str, twiml: str, event: str = "fall") -> str:
    sid, token = _env("TWILIO_ACCOUNT_SID"), _env("TWILIO_AUTH_TOKEN")
    ring_s = int(_env("CALL_RING_SECONDS", "25"))
    try:
        async with _client(sid, token) as client:
            who = {"To": number, "From": from_number(number)}
            made = await client.post(
                f"{API}/{sid}/Calls.json", data={**who, "Twiml": twiml, "Timeout": str(ring_s), "MachineDetection": "Enable"}
            )
            if made.status_code == 400:
                # Trial accounts refuse inline words and call options, so the message goes by link:
                # best first, ending with Twilio's sample so that the phone rings whatever happens.
                for source, url in _message_links(twiml, event):
                    made = await client.post(f"{API}/{sid}/Calls.json", data={**who, "Url": url})
                    log("phone_call_message_link", to=_masked(number), source=source, status=made.status_code)
                    if made.status_code < 400:
                        break
            made.raise_for_status()
            call_sid = made.json()["sid"]
            for _ in range(int((ring_s + 60) / POLL_S)):
                await asyncio.sleep(POLL_S)
                data = (await client.get(f"{API}/{sid}/Calls/{call_sid}.json")).json()
                status, by = data.get("status"), str(data.get("answered_by") or "")
                if by.startswith("machine"):
                    return "no_answer"  # voicemail is not a person
                if status == "in-progress" and by == "human":
                    return "answered"
                if status in FINAL:
                    return "answered" if status == "completed" else "failed" if status in ("failed", "canceled") else "no_answer"
        return "no_answer"
    except Exception as exc:  # noqa: BLE001 — a failed call must never stop the rest of the chain
        log("phone_call_error", provider="twilio", to=_masked(number), error=type(exc).__name__)
        return "failed"


def _record(parent_id: str, esc_id: str, who: str, result: str) -> None:
    get_repo().append_escalation_event(parent_id, esc_id, {"event": f"phone_{result}", "member": who, "at": clock.iso(clock.now())})
    log("phone_call", parent_id=parent_id, who=who, result=result)


def _still_needed(parent_id: str, esc_id: str) -> bool:
    return get_repo().active_escalation_id(parent_id) == esc_id


async def emergency_chain(parent_id: str, esc_id: str, alert: dict[str, Any]) -> None:
    repo = get_repo()
    profile = repo.get_profile(parent_id) or {}
    members = repo.list_members(parent_id)
    primary_id = _env("CALL_PRIMARY_MEMBER", "priya")
    backup = next((m for m in members if m.get("role") == "neighbour"), {"id": "backup"})
    language = profile.get("language", "en-IN")
    person = profile.get("full_name") or profile.get("name", "Aunty")
    event = what_happened(alert)
    line = words(person, profile.get("address", ""), event, language)

    result = await ring(_env("CALL_PRIMARY_NUMBER"), line, language, event)
    _record(parent_id, esc_id, primary_id, result)
    number = _env("CALL_SECONDARY_NUMBER")
    if result == "answered" or not number or not _still_needed(parent_id, esc_id):
        return
    if backup.get("role") == "neighbour":
        allowed = authorize(
            parent_id,
            principal=("Neighbour", backup["id"]),
            action="contact_neighbour",
            topic="safety",
            requested_by="Ally::coordinator",
            context={"severity": "critical", "tier": 2, "parent_confirmed": False, "escalation_timed_out": True},
            summary="Phone the neighbour: the family did not pick up",
        ).allowed
        if not allowed:
            return
    _record(parent_id, esc_id, backup["id"], await ring(number, line, language, event))


def start_if_emergency(parent_id: str, esc_id: str, alert: dict[str, Any]) -> bool:
    """Called as an escalation starts. Falls and Help presses ring; other check-ins do not."""
    if alert.get("kind") != "fall" or not configured():
        return False
    task = asyncio.get_running_loop().create_task(emergency_chain(parent_id, esc_id, alert))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)
    return True
