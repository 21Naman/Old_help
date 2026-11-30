"""Ally HTTP API (FastAPI). Runs under uvicorn, locally and on Render.

Every route is served under both /ally and /suraksha (the web app uses the latter)."""

from __future__ import annotations

import asyncio
import base64
import os
import sys
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path
from typing import Any, Literal

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fastapi import APIRouter, Depends, FastAPI, Header, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, Field

from agents import family_qa, orchestrator
from agents.schemas import HealthProbe
import auth
from auth import Identity, current_identity, require_family, require_parent, verify_device_key
from config import (
    CORS_ORIGINS,
    CRON_SECRET,
    DEMO_JOIN_CODE,
    DEV_TOOLS,
    FAMILY_ASK_DAILY_LIMIT,
    HOST,
    INPROC_SCHEDULER,
    LLM_FALLBACK_MODEL,
    LLM_MODEL,
    PARENT_ID,
    PORT,
    TTS_VOICE_EN,
    TTS_VOICE_HI,
    WISPR_API_KEY,
)
from core import clock
from core.errors import AllyError, Conflict, Forbidden, LLMError
from core.log import log
from escalation import handoff, tokens
from escalation import service as escalation
from llm.client import structured
from notify import push
from policy import consent
from proactive import calls, channel, home, reminders
from store.repo import get_repo
from voice import speech, stt

SWEEP_EVERY_S = int(os.getenv("ALLY_SWEEP_EVERY_S", "60"))


async def _sweep_forever() -> None:
    while True:
        await asyncio.sleep(SWEEP_EVERY_S)
        try:
            await orchestrator.sweep()
        except Exception as exc:  # keep the loop alive; the next minute tries again
            log("sweep_failed", error=repr(exc))


@asynccontextmanager
async def lifespan(_: FastAPI):
    task = asyncio.create_task(_sweep_forever()) if INPROC_SCHEDULER else None
    yield
    if task:
        task.cancel()


app = FastAPI(title="Ally", version="3.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["authorization", "content-type", "x-dev-member", "x-ally-device-key", "x-suraksha-device-key"],
)
api = APIRouter()

GENTLE_ERROR = {
    "hi-IN": "माफ़ कीजिए, मुझे अभी थोड़ी दिक्कत हो रही है। कृपया थोड़ी देर में फिर कोशिश करें।",
    "en-IN": "Sorry, I'm having a little trouble right now. Please try again in a moment.",
}


@app.exception_handler(AllyError)
async def ally_error_handler(request: Request, exc: AllyError) -> JSONResponse:
    log("request_error", path=request.url.path, code=exc.code, detail=exc.detail)
    body: dict[str, Any] = {"error": exc.code, "message": str(exc)}
    if isinstance(exc, LLMError):
        body["say"] = GENTLE_ERROR["hi-IN"]
        body["say_en"] = GENTLE_ERROR["en-IN"]
    return JSONResponse(status_code=exc.status, content=body)


# ---- models -----------------------------------------------------------------------------------


class WatchIn(BaseModel):
    kind: Literal["wake", "heartbeat", "first_movement", "activity", "im_okay", "fall", "help", "drop", "getup_ref", "getup_sample"] = "activity"
    steps: int | None = Field(default=None, ge=0)
    heart_rate: int | None = Field(default=None, ge=20, le=250)
    # After a fall (bible v5 L1/L4): the watch sends getup_ref once, then getup_sample every ~2 s.
    p_ref_hpa: float | None = Field(default=None, ge=300, le=1100)
    p_hpa: float | None = Field(default=None, ge=300, le=1100)
    arm_var: float | None = Field(default=None, ge=0)
    strides: int | None = Field(default=None, ge=0)
    spin_deg: float | None = Field(default=None, ge=0)
    on_wrist: bool | None = None
    charging: bool | None = None
    dropped: bool | None = None
    spo2: int | None = Field(default=None, ge=50, le=100)
    ppg_lost: bool | None = None
    # Which device sent it. Older watch builds omit it.
    source: Literal["watch", "phone"] = "watch"


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=200)


class ParentTextIn(BaseModel):
    text: str = Field(default="", max_length=600)


class AudioIn(BaseModel):
    audio_base64: str = Field(max_length=800_000)
    mime_type: str = "audio/wav"


class TtsIn(BaseModel):
    text: str = Field(min_length=1, max_length=600)
    language: Literal["hi-IN", "en-IN"] = "hi-IN"


class PeelaReplyIn(BaseModel):
    answer: Literal["spoke", "no_answer"]


class EscalationReplyIn(BaseModel):
    decision: Literal["accept", "decline", "arrived"]
    eta_min: int | None = Field(default=None, ge=1, le=240)


class TokenReplyIn(BaseModel):
    reply_token: str
    decision: Literal["accept", "decline"]


class NeighbourReplyIn(BaseModel):
    decision: Literal["confirm", "deny"]


class AskIn(BaseModel):
    question: str = Field(min_length=2, max_length=500)


class NoteIn(BaseModel):
    text: str = Field(min_length=1, max_length=280)


class PushSubIn(BaseModel):
    subscription: dict[str, Any]


class ConfirmIn(BaseModel):
    yes: bool


# ---- health -----------------------------------------------------------------------------------


@app.get("/health")
def health() -> dict[str, Any]:
    return {"ok": True, "service": "ally"}


@app.get("/health/deep")
async def health_deep() -> dict[str, Any]:
    probe = await structured(
        "health_probe", "You are a health check.", "Return ok=true and word='ready'.", HealthProbe, max_turns=2
    )
    return {
        "ok": probe.ok,
        "model": LLM_MODEL,
        "fallback_model": LLM_FALLBACK_MODEL or None,
        "stt": "wispr+groq-whisper" if WISPR_API_KEY else "groq-whisper",
        "tts": f"edge-tts:{TTS_VOICE_HI},{TTS_VOICE_EN}",
        "time": clock.iso(clock.now()),
    }


# ---- sign in & scheduler ----------------------------------------------------------------------


@api.post("/auth/login")
def login(body: LoginIn) -> dict[str, Any]:
    return auth.login(body.username, body.password)


@api.post("/cron/sweep")
async def cron_sweep(x_cron_secret: str | None = Header(default=None)) -> dict[str, Any]:
    """Hit every minute by an external cron (also keeps a free-tier instance awake)."""
    import hmac

    if not CRON_SECRET or not x_cron_secret or not hmac.compare_digest(x_cron_secret, CRON_SECRET):
        raise Forbidden("Unknown caller.")
    return await orchestrator.sweep()


# ---- shared state -----------------------------------------------------------------------------


@api.get("/state")
def get_state(identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    return orchestrator.snapshot(identity.parent_id, viewer="parent" if identity.is_parent else identity.member_id)


@api.get("/proactive/pending")
def pending_messages(identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    skip = channel.WATCH_KINDS if identity.is_parent and _watch_listening(identity.parent_id) else ()
    return {"messages": channel.claim(identity.parent_id, identity.audience, skip_kinds=skip)}


def _watch_listening(parent_id: str) -> bool:
    seen = get_repo().get_day(parent_id, clock.local_date()).get("watch_polled_at")
    return bool(seen) and clock.now() - clock.parse_iso(seen) < timedelta(seconds=45)


@api.get("/parent/home")
def parent_home(identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    require_parent(identity)
    return home.view(identity.parent_id)


class SetupIn(BaseModel):
    fall_neighbour: str | None = Field(default=None, max_length=32)


@api.post("/parent/setup")
def parent_setup(body: SetupIn, identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    require_parent(identity)
    if not home.set_fall_neighbour(identity.parent_id, body.fall_neighbour):
        raise Forbidden("That is not one of your neighbours.")
    return home.view(identity.parent_id)


@api.post("/parent/help")
async def parent_help(identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    """The big Help button on her own screen: same as the phone's and the watch's."""
    require_parent(identity)
    return await orchestrator.on_watch(identity.parent_id, "help", source="phone")


@api.post("/parent/sleep")
def parent_sleep(identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    """Her "Good night" button."""
    require_parent(identity)
    get_repo().update_day(identity.parent_id, clock.local_date(), sleep_at=clock.iso(clock.now()))
    return {"ok": True}


@api.get("/neighbour/ask")
def neighbour_ask(identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    require_family(identity)
    return home.neighbour_view(identity.parent_id, identity.member_id)


@api.get("/parent/fall")
def parent_fall(identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    require_parent(identity)
    return orchestrator.fall_status(identity.parent_id)


@api.post("/proactive/{msg_id}/ack")
def ack_message(msg_id: str, identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    msg = get_repo().get_message(identity.parent_id, msg_id)
    if not msg or msg.get("audience") != identity.audience:
        raise Forbidden("Not your message.")
    channel.acknowledge(identity.parent_id, msg_id)
    if msg.get("kind") == "reminder":
        reminders.mark_done(identity.parent_id, str((msg.get("data") or {}).get("reminder_id")))
    return {"ok": True}


# ---- push -------------------------------------------------------------------------------------


@api.get("/push/vapid-public-key")
def vapid_key() -> dict[str, Any]:
    return {"key": push.vapid_public_key()}


@api.post("/push/subscribe")
def push_subscribe(body: PushSubIn, identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    return {"ok": True, "id": push.subscribe(identity.parent_id, identity.audience, body.subscription)}


@api.delete("/push/subscribe")
def push_unsubscribe(body: PushSubIn, identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    push.unsubscribe(identity.parent_id, identity.audience, str(body.subscription.get("endpoint") or ""))
    return {"ok": True}


# ---- parent -----------------------------------------------------------------------------------


@api.post("/parent/text")
async def parent_text(body: ParentTextIn, identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    require_parent(identity)
    result = await orchestrator.on_parent_turn(identity.parent_id, body.text.strip(), source="text")
    return {**result, "state": orchestrator.snapshot(identity.parent_id, viewer="parent")}


@api.post("/parent/audio")
async def parent_audio(body: AudioIn, identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    require_parent(identity)
    profile = get_repo().get_profile(identity.parent_id) or {}
    try:
        raw = base64.b64decode(body.audio_base64, validate=True)
    except ValueError as exc:
        raise Forbidden("That recording could not be read.", detail=repr(exc)) from exc
    transcript = await stt.transcribe(raw, profile.get("language", "hi-IN"))
    if not transcript.text:
        return {
            "stt_empty": True,
            "transcript_in": "",
            "say": None,
            "state": orchestrator.snapshot(identity.parent_id, viewer="parent"),
        }
    result = await orchestrator.on_parent_turn(
        identity.parent_id,
        transcript.text,
        source="voice",
        language=transcript.language,
        duration_sec=transcript.duration_sec,
    )
    return {
        **result,
        "stt_empty": False,
        "transcript_in": transcript.text,
        "state": orchestrator.snapshot(identity.parent_id, viewer="parent"),
    }


@api.post("/companion/start")
async def companion_start(identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    require_parent(identity)
    result = await orchestrator.on_parent_turn(identity.parent_id, "", source="open")
    return {**result, "state": orchestrator.snapshot(identity.parent_id, viewer="parent")}


@api.post("/tts")
async def tts(body: TtsIn, identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    require_parent(identity)
    return await speech.synthesize(body.text, body.language)


@api.post("/im-okay")
async def im_okay(identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    require_parent(identity)
    result = await orchestrator.on_im_okay_button(identity.parent_id, source="tablet")
    return {**result, "state": orchestrator.snapshot(identity.parent_id, viewer="parent")}


@api.get("/parent/audit")
def parent_audit(identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    require_parent(identity)
    repo = get_repo()
    names = {m["id"]: m["name"] for m in repo.list_members(identity.parent_id)}
    rows = repo.list_audit(identity.parent_id, limit=100)
    return {
        "entries": [
            {
                **{k: r.get(k) for k in ("id", "at", "decision", "action", "topic", "reason", "policy_ids", "requested_by", "summary", "outcome")},
                "who": names.get(r.get("principal_id"), r.get("principal_id")),
                "who_type": r.get("principal_type"),
            }
            for r in rows
            if r.get("principal_type") != "Parent"
        ]
    }


@api.get("/parent/consent")
def parent_consent(identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    require_parent(identity)
    repo = get_repo()
    return {
        "base": consent.base_rules(),
        "rules": repo.list_consents(identity.parent_id, statuses=("active", "pending_confirm")),
    }


@api.post("/parent/consent/{rule_id}/confirm")
def confirm_consent(rule_id: str, body: ConfirmIn, identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    require_parent(identity)
    rule = consent.confirm_rule(identity.parent_id, rule_id, body.yes)
    if not rule:
        raise Conflict("That rule is no longer waiting for confirmation.")
    return {"rule": {k: v for k, v in rule.items() if k != "cedar"}}


@api.delete("/parent/consent/{rule_id}")
def revoke_consent(rule_id: str, identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    require_parent(identity)
    if not consent.revoke_rule(identity.parent_id, rule_id):
        raise Conflict("That rule is not active.")
    return {"ok": True}


@api.post("/escalations/{esc_id}/neighbour")
async def neighbour_reply(esc_id: str, body: NeighbourReplyIn, identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    require_parent(identity)
    await escalation.reply(identity.parent_id, esc_id, responder="parent", decision=body.decision)
    return escalation.view(identity.parent_id, esc_id)


# ---- family -----------------------------------------------------------------------------------


@api.get("/dashboard")
def dashboard(identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    require_family(identity)
    repo = get_repo()
    pid = identity.parent_id
    decision = consent.authorize(
        pid,
        principal=("Neighbour" if _is_neighbour(identity) else "Family", identity.member_id),
        action="view_dashboard",
        topic="routine",
        requested_by=f"Family::{identity.member_id}",
        summary="Opened the family dashboard",
        audit_dedupe_key=f"dashboard#{identity.member_id}#{clock.now().strftime('%Y-%m-%dT%H')}",
    )
    if not decision.allowed:
        raise Forbidden("Aunty hasn't shared her dashboard with you.")
    health_ok = _allowed_silently(pid, identity, "read_day_log", "health")
    mood_ok = _allowed_silently(pid, identity, "read_day_log", "mood")
    days = repo.list_days(pid, clock.days_ago(13), clock.local_date())
    return {
        "days": [
            {
                "date": d["date"],
                "wake_at": d.get("wake_at"),
                "checkin_at": d.get("checkin_at"),
                "reminders_done": d.get("reminders_done", 0),
                "simulated": bool(d.get("simulated")),
                "mood": d.get("mood") if mood_ok else None,
                "unwell_reported": d.get("unwell_reported") if health_ok else None,
            }
            for d in days
        ],
        "alerts": [_without_health(_family_alert(a, neighbour=_is_neighbour(identity)), health_ok) for a in repo.list_alerts(pid, limit=10)],
        "escalations": [escalation.view(pid, e["id"]) for e in repo.list_escalations(pid, limit=3)],
        "shared": {"health": health_ok, "mood": mood_ok},
        "today": home.today_for_family(pid, health_ok=health_ok),
        "calls": calls.listing(pid),
        "phone_calls": [e for x in repo.list_escalations(pid, limit=1) if x.get("status") not in ("resolved", "stopped") for e in x.get("timeline", []) if str(e.get("event", "")).startswith("phone_")],
    }


class CallTimeIn(BaseModel):
    at: str | None = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    done: bool = False


@api.post("/family/calls/{call_id}")
async def family_call(call_id: str, body: CallTimeIn, identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    """Her wish to talk: give it a time, or mark that you spoke."""
    require_family(identity)
    if body.done:
        ok = calls.finish(identity.parent_id, call_id)
    elif body.at:
        ok = await calls.schedule(identity.parent_id, call_id, identity.member_id, body.at) is not None
    else:
        ok = False
    if not ok:
        raise Conflict("That call request is no longer open.")
    return {"ok": True}


@api.get("/alerts/{alert_id}")
def alert_detail(alert_id: str, identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    require_family(identity)
    repo = get_repo()
    pid = identity.parent_id
    alert = repo.get_alert(pid, alert_id)
    if not alert:
        raise Forbidden("Alert not found.")
    profile = repo.get_profile(pid) or {}
    esc = repo.get_escalation(pid, alert["escalation_id"], consistent=False) if alert.get("escalation_id") else None
    audit = [
        {k: r.get(k) for k in ("at", "principal_id", "action", "topic", "decision", "reason")}
        for r in repo.list_audit(pid, limit=100)
        if r["at"] >= alert["created_at"] and r.get("requested_by") in ("Ally::coordinator",)
    ]
    words_ok = _allowed_silently(pid, identity, "read_conversation", "conversation")
    return {
        "alert": _without_health(alert, _allowed_silently(pid, identity, "read_day_log", "health")),
        "baseline": profile.get("baseline"),
        "escalation": {k: v for k, v in (esc or {}).items() if k != "machine"} or None,
        "consent_decisions": list(reversed(audit)),
        "parent_words": None if not words_ok else [],
        "parent_words_note": None if words_ok else f"{profile.get('name', 'Aunty')} keeps her conversations private.",
    }


@api.post("/alerts/{alert_id}/peela")
async def peela_reply(alert_id: str, body: PeelaReplyIn, identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    """Yellow tier: the child says whether they reached her (bible v5 L4)."""
    require_family(identity)
    return await orchestrator.peela_reply(identity.parent_id, alert_id, identity.member_id, body.answer)


@api.post("/family/ask")
async def family_ask(body: AskIn, identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    require_family(identity)
    repo = get_repo()
    count = repo.increment_day(identity.parent_id, clock.local_date(), f"asks_{identity.member_id}", limit=FAMILY_ASK_DAILY_LIMIT)
    if count < 0:
        raise Conflict("You've reached today's question limit.")
    member = repo.get_member(identity.parent_id, identity.member_id)
    if not member:
        raise Forbidden("Unknown family member.")
    result, guard = await family_qa.answer(identity.parent_id, member, body.question)
    return {**result.model_dump(), "denied_tools": guard.denied_tools}


@api.post("/family/note")
async def family_note(body: NoteIn, identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    require_family(identity)
    repo = get_repo()
    member = repo.get_member(identity.parent_id, identity.member_id) or {"name": identity.member_id}
    decision = consent.authorize(
        identity.parent_id,
        principal=("Family", identity.member_id),
        action="send_note",
        topic="self",
        requested_by=f"Family::{identity.member_id}",
        summary=f"Note to parent: {body.text[:80]}",
    )
    if not decision.allowed:
        raise Forbidden("Notes aren't enabled for you.")
    msg = await channel.post(
        identity.parent_id,
        audience="parent",
        kind="family_note",
        title=f"A note from {member['name']}",
        body=body.text,
        related_id=f"note#{identity.member_id}#{clock.iso(clock.now())}",
        data={"from": identity.member_id, "from_name": member["name"]},
    )
    return {"ok": True, "id": msg["id"]}


@api.get("/escalations/{esc_id}")
def get_escalation(esc_id: str, identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    return escalation.view(identity.parent_id, esc_id)


@api.post("/escalations/{esc_id}/reply")
async def escalation_reply(esc_id: str, body: EscalationReplyIn, identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    require_family(identity)
    esc = await escalation.reply(identity.parent_id, esc_id, responder=identity.member_id, decision=body.decision, eta_min=body.eta_min)
    return {k: v for k, v in esc.items() if k != "machine"}


@api.get("/escalations/{esc_id}/handoff")
def escalation_handoff(esc_id: str, identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    require_family(identity)
    return handoff.note(identity.parent_id, esc_id, identity.member_id)


@api.post("/escalations/reply")
async def escalation_token_reply(body: TokenReplyIn) -> dict[str, Any]:
    """Called from the service worker's notification action (no JWT available there)."""
    claims = tokens.verify(body.reply_token)
    esc = await escalation.reply(
        claims["parent_id"],
        claims["esc_id"],
        responder=claims["contact"],
        decision=body.decision,
        token_version=claims["token_version"],
    )
    return {"ok": True, "status": esc.get("status")}


# ---- devices: watch, phone, guard handset ------------------------------------------------------


def _device_key(x_ally_device_key: str | None, x_suraksha_device_key: str | None) -> str | None:
    return x_ally_device_key or x_suraksha_device_key


@api.post("/watch")
@api.post("/device")
async def device_event(
    body: WatchIn,
    x_ally_device_key: str | None = Header(default=None),
    x_suraksha_device_key: str | None = Header(default=None),
) -> dict[str, Any]:
    verify_device_key(_device_key(x_ally_device_key, x_suraksha_device_key), body.source)
    extra = body.model_dump(
        exclude_none=True,
        include={"p_ref_hpa", "p_hpa", "arm_var", "strides", "spin_deg", "on_wrist", "charging", "dropped", "spo2", "ppg_lost"},
    )
    return await orchestrator.on_watch(
        PARENT_ID, body.kind, steps=body.steps, heart_rate=body.heart_rate, source=body.source, extra=extra
    )


# ---- watch voice (device key, no user login): the fall conversation happens on her wrist ------


async def _spoken(text: str | None, language: str) -> dict[str, Any]:
    """Attach edge-tts audio to a line the backend chose. If TTS fails the watch still shows the text."""
    if not text:
        return {"say": None, "audio_base64": None, "mime_type": None}
    try:
        audio = await speech.synthesize(text, language)
        return {"say": text, "audio_base64": audio["audio_base64"], "mime_type": audio["mime_type"]}
    except Exception as exc:  # noqa: BLE001
        log("device_tts_failed", error=repr(exc))
        return {"say": text, "audio_base64": None, "mime_type": None}


@api.post("/device/fall")
async def device_fall(
    x_ally_device_key: str | None = Header(default=None),
    x_suraksha_device_key: str | None = Header(default=None),
) -> dict[str, Any]:
    """Same as POST /watch {kind: fall}, plus the question as audio so the watch can speak it."""
    verify_device_key(_device_key(x_ally_device_key, x_suraksha_device_key), "watch")
    out = await orchestrator.on_watch(PARENT_ID, "fall", source="watch")
    return {**out, **(await _spoken(out.get("question"), out.get("language", "hi-IN")))}


@api.post("/device/answer")
async def device_answer(
    body: AudioIn,
    x_ally_device_key: str | None = Header(default=None),
    x_suraksha_device_key: str | None = Header(default=None),
) -> dict[str, Any]:
    """Her spoken answer, recorded on the watch: Wispr Flow -> companion -> (after a fall) Get-Up Vote."""
    verify_device_key(_device_key(x_ally_device_key, x_suraksha_device_key), "watch")
    profile = get_repo().get_profile(PARENT_ID) or {}
    language = profile.get("language", "hi-IN")
    try:
        raw = base64.b64decode(body.audio_base64, validate=True)
    except ValueError as exc:
        raise Forbidden("That recording could not be read.", detail=repr(exc)) from exc
    transcript = await stt.transcribe(raw, language)
    if not transcript.text:
        again = "माफ़ कीजिए, फिर से बोलिए।" if language == "hi-IN" else "Sorry, please say that again."
        return {"stt_empty": True, "transcript_in": "", **(await _spoken(again, language))}
    result = await orchestrator.on_parent_turn(
        PARENT_ID, transcript.text, source="watch", language=transcript.language, duration_sec=transcript.duration_sec
    )
    spoken = await _spoken(result.get("say"), result.get("language") or language)
    return {**{k: v for k, v in result.items() if k not in ("say",)}, "stt_empty": False, "transcript_in": transcript.text, **spoken}


@api.get("/device/pending")
async def device_pending(
    x_ally_device_key: str | None = Header(default=None),
    x_suraksha_device_key: str | None = Header(default=None),
) -> dict[str, Any]:
    """Messages for her (stay updates, 'I believe you', who is coming) with audio, for the watch to speak."""
    verify_device_key(_device_key(x_ally_device_key, x_suraksha_device_key), "watch")
    language = (get_repo().get_profile(PARENT_ID) or {}).get("language", "hi-IN")
    get_repo().update_day(PARENT_ID, clock.local_date(), watch_polled_at=clock.iso(clock.now()))
    messages = channel.claim(PARENT_ID, "parent")
    return {"messages": [{"id": m["id"], "kind": m["kind"], **(await _spoken(m["body"], language))} for m in messages]}


@api.get("/guard/call")
async def guard_call(
    speak: bool = False,
    x_ally_device_key: str | None = Header(default=None),
    x_suraksha_device_key: str | None = Header(default=None),
) -> dict[str, Any]:
    """The neighbour's handset polls this; it rings once the workflow has asked the neighbour."""
    verify_device_key(_device_key(x_ally_device_key, x_suraksha_device_key), "guard")
    call = handoff.guard_call(PARENT_ID)
    if speak and call.get("ringing") and call.get("say"):
        try:
            clip = await speech.synthesize(call["say"], "en-IN")
            call["tts"] = {"audio_base64": clip["audio_base64"], "mime_type": clip["mime_type"]}
        except Exception as exc:  # he reads it instead
            log("guard_tts_failed", error=repr(exc))
    return call


# ---- dev only ---------------------------------------------------------------------------------

if DEV_TOOLS:

    @api.post("/dev/sweep")
    async def dev_sweep() -> dict[str, Any]:
        return await orchestrator.sweep()


# ---- demo: /join (judge-as-Priya) and the live board ------------------------------------------


class JoinIn(BaseModel):
    code: str = Field(min_length=1, max_length=64)
    member: str = Field(default="priya", max_length=32)


@api.get("/join", response_class=HTMLResponse)
def join_page() -> str:
    return (ROOT / "web" / "join.html").read_text(encoding="utf-8")


@api.post("/demo/join")
def demo_join(body: JoinIn) -> dict[str, Any]:
    """Swap the demo code for a family login as one seeded member. Off unless the code is set."""
    import hmac

    if not DEMO_JOIN_CODE or not hmac.compare_digest(body.code.strip(), DEMO_JOIN_CODE):
        raise Forbidden("That code doesn't match.")
    member = get_repo().get_member(PARENT_ID, body.member)
    if not member:
        raise Forbidden("Unknown family member.")
    token = auth.issue_token({"username": f"demo-{member['id']}", "group": "family", "parent_id": PARENT_ID, "member_id": member["id"]})
    return {"token": token, "member_id": member["id"], "name": member.get("name", member["id"])}


@api.get("/live")
def live(identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    """What a helper needs right now: the latest fall, its tier and votes, and who is coming."""
    require_family(identity)
    repo = get_repo()
    pid = identity.parent_id
    profile = repo.get_profile(pid) or {}
    fall = next((a for a in repo.list_alerts(pid, limit=10) if a.get("kind") == "fall"), None)
    esc = repo.get_escalation(pid, fall["escalation_id"], consistent=False) if fall and fall.get("escalation_id") else None
    neighbour = _is_neighbour(identity)
    return {
        "me": identity.member_id,
        "parent_name": profile.get("name", "Aunty"),
        "naive_mode": orchestrator.NAIVE_MODE,
        "ai_off": orchestrator.AI_OFF,
        "names": {m["id"]: m.get("name", m["id"]) for m in repo.list_members(pid)},
        "fall": None if not fall else {
            "id": fall["id"],
            "created_at": fall.get("created_at"),
            "status": fall.get("status"),
            "tier": fall.get("fall_tier"),
            "help_pressed": bool(fall.get("help_pressed")),
            "votes": None if neighbour else fall.get("votes"),
            "flags": None if neighbour else fall.get("flags"),
            "peela_member": fall.get("peela_member"),
            "peela_due_at": fall.get("peela_due_at"),
        },
        "escalation": None if not esc else {
            k: esc.get(k)
            for k in ("id", "status", "current_contact", "parallel", "responder", "eta_min", "eta_at", "still_on_floor", "arrived_at")
        },
    }


class SwitchesIn(BaseModel):
    naive: bool | None = None
    ai_off: bool | None = None


def _demo_only(identity: Identity) -> None:
    require_family(identity)
    if not (DEMO_JOIN_CODE or DEV_TOOLS):
        raise Forbidden("Demo controls are off.")


@api.get("/board", response_class=HTMLResponse)
def board_page() -> str:
    return (ROOT / "web" / "board.html").read_text(encoding="utf-8")


@api.post("/demo/switches")
def demo_switches(body: SwitchesIn, identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    """Projector toggles. In-process only: fine for one demo server, not for production."""
    _demo_only(identity)
    if body.naive is not None:
        orchestrator.NAIVE_MODE = body.naive
    if body.ai_off is not None:
        orchestrator.AI_OFF = body.ai_off
    log("demo_switches", naive=orchestrator.NAIVE_MODE, ai_off=orchestrator.AI_OFF, by=identity.member_id)
    return {"naive_mode": orchestrator.NAIVE_MODE, "ai_off": orchestrator.AI_OFF}


_SHOWN_SIGNALS = {"fall", "im_okay", "getup_ref", "drop"}


@api.get("/demo/timeline")
def demo_timeline(identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    """Everything that happened around the latest fall, in order, for the projector REPLAY.
    Demo only: it shows Aunty's words, which the normal family views keep private."""
    _demo_only(identity)
    repo = get_repo()
    pid = identity.parent_id
    fall = next((a for a in repo.list_alerts(pid, limit=10) if a.get("kind") == "fall"), None)
    if not fall:
        return {"fall": None, "items": []}
    start = clock.parse_iso(fall["created_at"]) - timedelta(seconds=5)
    since = clock.iso(start)
    items: list[dict[str, Any]] = []
    samples = 0
    for sig in repo.signals_between(pid, start, clock.now() + timedelta(seconds=1)):
        kind = sig.get("kind")
        if kind == "getup_sample":
            samples += 1
            if samples % 5 != 1:  # every ~10 s is enough to see the trend
                continue
        elif kind not in _SHOWN_SIGNALS:
            continue
        detail = {k: sig.get(k) for k in ("p_ref_hpa", "p_hpa", "steps", "heart_rate", "charging") if sig.get(k) is not None}
        items.append({"at": sig["at"], "lane": "watch", "what": kind, "detail": detail})
    for turn in repo.recent_turns(pid, limit=40):
        if turn["at"] >= since:
            items.append({"at": turn["at"], "lane": "amma" if turn["speaker"] == "parent" else "ally", "what": turn["text"]})
    for msg in repo.messages_since(pid, since):
        items.append({"at": msg.get("created_at"), "lane": "message", "what": msg.get("kind"), "to": msg.get("audience"), "body": msg.get("body")})
    esc = repo.get_escalation(pid, fall["escalation_id"], consistent=False) if fall.get("escalation_id") else None
    for ev in (esc or {}).get("timeline", []):
        items.append({"at": ev.get("at"), "lane": "escalation", "what": ev.get("event"), "detail": {k: v for k, v in ev.items() if k not in ("at", "event")}})
    # Same-second ties: watch, then Ally's question, her answer, Ally's reply, then who was told.
    rank = {"watch": 0, "amma": 2, "ally": 3, "message": 4, "escalation": 5}
    items.sort(key=lambda i: (i.get("at") or "", 1 if i["lane"] == "message" and i.get("to") == "parent" and i.get("what") == "investigation" else rank[i["lane"]]))
    return {
        "fall": {k: fall.get(k) for k in ("id", "created_at", "status", "fall_tier", "votes", "flags", "peela_member")},
        "items": items,
    }


def _family_alert(alert: dict[str, Any], *, neighbour: bool) -> dict[str, Any]:
    view = orchestrator._alert_view(alert)
    if alert.get("kind") == "fall":
        view.update({k: alert.get(k) for k in ("fall_tier", "peela_member", "help_pressed")})
        view.update({k: None if neighbour else alert.get(k) for k in ("votes", "flags")})
    return view


def _without_health(alert: dict[str, Any], health_ok: bool) -> dict[str, Any]:
    """The judge's reasons quote what she said about her health; drop them for anyone she blocked."""
    if health_ok or not alert.get("judgment"):
        return alert
    return {**alert, "judgment": {**alert["judgment"], "reasons": []}}


def _is_neighbour(identity: Identity) -> bool:
    member = get_repo().get_member(identity.parent_id, identity.member_id) or {}
    return member.get("role") == "neighbour"


def _allowed_silently(parent_id: str, identity: Identity, action: str, topic: str) -> bool:
    return consent.authorize(
        parent_id,
        principal=("Neighbour" if _is_neighbour(identity) else "Family", identity.member_id),
        action=action,
        topic=topic,
        requested_by=f"Family::{identity.member_id}",
        audit=False,
    ).allowed


app.include_router(api, prefix="/ally")
app.include_router(api, prefix="/suraksha")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app:app", host=HOST, port=PORT, reload=True)
