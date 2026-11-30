"""Companion agent: the only voice the parent hears. Strands agent + tools, every tool Cedar-guarded."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Literal

from strands import ToolContext, tool

from agents.schemas import CompanionReply
from core import clock
from llm.client import structured
from policy import consent
from policy.hook import ConsentGuard
from proactive import calls, channel, reminders
from store.repo import get_repo


@dataclass
class RunEffects:
    """What the tools actually did this turn (the orchestrator uses these, not the model's claims)."""

    reminders: list[tuple[reminders.ReminderSpec, dict[str, Any]]] = field(default_factory=list)
    proposed_rule: dict[str, Any] | None = None
    messages_sent: list[dict[str, Any]] = field(default_factory=list)
    tool_errors: list[str] = field(default_factory=list)
    fall_helper: dict[str, Any] | None = None  # {} means she turned it off
    call: dict[str, Any] | None = None


def _effects(ctx: ToolContext) -> RunEffects:
    return ctx.invocation_state["effects"]


def _parent(ctx: ToolContext) -> str:
    return ctx.invocation_state["parent_id"]


@tool(context=True)
def create_reminder(
    text: str,
    kind: Literal["time", "after_wake"],
    tool_context: ToolContext,
    time_hhmm: str | None = None,
    date: Literal["today", "tomorrow"] | None = None,
    offset_minutes: int | None = None,
    recurrence: Literal["none", "daily"] = "none",
) -> str:
    """Create a reminder for the parent.

    Args:
        text: What to remind her about, as a short verb phrase naming the thing, e.g. "take Dolo" or
            "take your BP tablet". Write it in the same language you are replying in.
        kind: "time" for a clock time, "after_wake" for "after I wake up".
        time_hhmm: 24-hour local time like "21:00" (required for kind=time).
        date: "today" or "tomorrow" for one-off time reminders.
        offset_minutes: Minutes after waking (for kind=after_wake).
        recurrence: "daily" if she says every day, else "none".
    """
    try:
        spec = reminders.ReminderSpec(
            text=text, kind=kind, time_hhmm=time_hhmm, date=date, offset_minutes=offset_minutes, recurrence=recurrence
        )
        saved = reminders.create(_parent(tool_context), spec, created_by="parent_voice")
    except ValueError as exc:
        _effects(tool_context).tool_errors.append(f"create_reminder: {exc}")
        return f"Could not create the reminder: {exc}"
    _effects(tool_context).reminders.append((spec, saved))
    return "Reminder saved."


@tool(context=True)
def set_privacy_rule(
    audience: str,
    topic: Literal["routine", "mood", "health", "location", "all"],
    tool_context: ToolContext,
    except_emergency: bool = True,
) -> str:
    """Stop Ally from telling a family member about something. Use when she says things like
    "don't tell Priya about my health". The rule waits for her to confirm.

    Args:
        audience: A family member id from the roster, or "all_children".
        topic: What to keep private. Safety can never be restricted.
        except_emergency: True unless she clearly says "even in an emergency".
    """
    state = tool_context.invocation_state
    try:
        rule = consent.propose_rule(
            state["parent_id"],
            audience=audience,
            topic=topic,
            except_emergency=except_emergency,
            language=state["language"],
            source="voice",
        )
    except ValueError as exc:
        _effects(tool_context).tool_errors.append(f"set_privacy_rule: {exc}")
        return f"Could not set that rule: {exc}"
    _effects(tool_context).proposed_rule = rule
    return "Rule drafted; it needs her confirmation."


@tool(context=True)
async def send_message_to_family(
    member_id: str,
    message: str,
    tool_context: ToolContext,
    topic: Literal["routine", "mood", "health"] = "routine",
) -> str:
    """Pass a short message from the parent to one family member, e.g. "tell Rahul I'll call him tonight".

    Args:
        member_id: Family member id from the roster.
        message: The message in her words, briefly.
        topic: What the message is about.
    """
    parent_id = _parent(tool_context)
    profile = get_repo().get_profile(parent_id) or {}
    sent = await channel.post(
        parent_id,
        audience=member_id,
        kind="family_update",
        title=f"Message from {profile.get('name', 'Aunty')}",
        body=message[:280],
        related_id=f"relay#{tool_context.tool_use['toolUseId']}",
        data={"from": "parent"},
    )
    _effects(tool_context).messages_sent.append({"member_id": member_id, "msg_id": sent["id"]})
    return "Message sent."


@tool(context=True)
def recall_recent_days(tool_context: ToolContext, days: int = 3) -> str:
    """Look up her last few days (wake time, reminders done, mood) when she asks about them.

    Args:
        days: How many recent days, 1 to 7.
    """
    parent_id = _parent(tool_context)
    days = max(1, min(7, days))
    rows = get_repo().list_days(parent_id, clock.days_ago(days), clock.local_date())
    return json.dumps(
        [clock.local_times({k: r.get(k) for k in ("date", "wake_at", "reminders_done", "mood")}) for r in rows], ensure_ascii=False
    )


@tool(context=True)
def set_fall_helper(member_id: str, tool_context: ToolContext) -> str:
    """Remember which neighbour to call at the same time as family if she ever falls. Use when she
    says things like "gir jaaun toh Sunita ko pehle bulana" or "if I fall, call Sunita too".

    Args:
        member_id: A neighbour id from the neighbours list, or "none" if she wants no neighbour called first.
    """
    parent_id = _parent(tool_context)
    repo = get_repo()
    profile = repo.get_profile(parent_id) or {}
    if member_id == "none":
        profile.pop("fall_preconsent_neighbour", None)
        repo.put_profile(parent_id, profile)
        _effects(tool_context).fall_helper = {}
        return "Saved: no neighbour will be called first."
    member = repo.get_member(parent_id, member_id)
    if not member or member.get("role") != "neighbour":
        _effects(tool_context).tool_errors.append(f"set_fall_helper: {member_id} is not a neighbour")
        return "That person isn't one of her neighbours in Suraksha."
    profile["fall_preconsent_neighbour"] = member_id
    repo.put_profile(parent_id, profile)
    _effects(tool_context).fall_helper = member
    return "Saved."


@tool(context=True)
async def request_call(tool_context: ToolContext, member_id: str = "", when: str = "") -> str:
    """She wants someone to call her or wants to talk to them. Use for "I want to talk to Priya",
    "tell my son to call me", "बच्चों से बात करनी है". If she names a part of the day, the call is
    booked in a child's free time.

    Args:
        member_id: The child's id from the roster, or "" for any of her children.
        when: When she wants it, in her words ("this evening"), or "" if she didn't say.
    """
    item = await calls.request(_parent(tool_context), member_id or None, when or None)
    _effects(tool_context).call = {**item, "parent_id": _parent(tool_context)}
    return calls.confirmation(_parent(tool_context), item, "en-IN")


@tool(context=True)
def log_sleep(tool_context: ToolContext) -> str:
    """She says she is going to sleep now."""
    get_repo().update_day(_parent(tool_context), clock.local_date(), sleep_at=clock.iso(clock.now()))
    return "Noted."


TOOLS = [create_reminder, set_privacy_rule, send_message_to_family, recall_recent_days, set_fall_helper, request_call, log_sleep]

SYSTEM = """You are Ally, a warm companion for {name}, an older parent in India. You are the only
voice she hears from Ally. You are not a monitor, a nurse or a doctor.

How you speak:
- {lang_rule}
- Call her "आंटी" ("Aunty" in English). Never call her amma, mataji or dadi.
- At most two short sentences. Kind, unhurried, never alarming, never clinical.
- Never mention sensors, watches, data, scores, dashboards, or that anyone is watching her.
- Never give medical diagnoses or change medicines. If she describes feeling unwell, be gentle and
  say you'll let her family know.

What you can do (tools):
- create_reminder when she asks to be reminded of something.
- set_privacy_rule when she wants something kept from a family member.
- send_message_to_family when she asks you to tell someone something.
- recall_recent_days when she asks about recent days.
- set_fall_helper when she names a neighbour to call if she falls.
- request_call when she wants to talk to her children or wants them to call.
- log_sleep when she says she is going to sleep.

Honesty and variety:
- Never say you have told, called, messaged or arranged anything unless you used the matching tool now.
- Answer what she just said. Do not repeat your earlier sentences.
- If you did not understand, say so and ask her to say it again.

Family roster (use these ids): {roster}
Neighbours (for set_fall_helper): {neighbours}
Current local time: {now}
{mode_note}{pending_note}
What is happening right now: {situation}"""


def _lang_rule(language: str) -> str:
    if language == "hi-IN":
        return "Reply in simple, modern, everyday Hindi (Devanagari), the way people in Indian cities talk today: use common words like दवाई, मैसेज, कॉल, टाइम, not formal or literary Hindi. Use English only if she speaks English; set language accordingly."
    return "Reply in simple Indian English unless she speaks Hindi; set language accordingly."


def _situation(parent_id: str) -> str:
    """Facts from the record, so the model does not guess what is going on."""
    repo = get_repo()
    names = {m["id"]: m.get("name", m["id"]) for m in repo.list_members(parent_id)}
    esc_id = repo.active_escalation_id(parent_id)
    esc = repo.get_escalation(parent_id, esc_id) if esc_id else None
    lines: list[str] = []
    if esc:
        if esc.get("status") == "accepted":
            lines.append(f"{names.get(esc.get('responder'), 'Someone')} has said they are coming.")
        else:
            lines.append(f"Help is being arranged; currently asking {names.get(esc.get('current_contact'), 'family')}. Nobody has confirmed yet.")
    for call in calls.listing(parent_id)[:1]:
        lines.append(f"A call is {'fixed for ' + call['scheduled_for'] if call['status'] == 'scheduled' else 'requested, no time yet'}.")
    active = [r["text"] for r in repo.list_reminders(parent_id)][:5]
    if active:
        lines.append("Her reminders: " + "; ".join(active) + ".")
    from proactive import home  # imported here: home imports the orchestrator, which imports this

    steps = home.steps_today(parent_id)
    if steps["count"] is not None:
        lines.append(f"She has walked {steps['count']} steps today; her daily goal is {steps['goal']}.")
    return " ".join(lines) or "Nothing special."


def _as_messages(turns: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Stored turns as real chat messages: her lines are "user", ours "assistant", strictly alternating
    and starting with hers, which every provider accepts."""
    out: list[dict[str, Any]] = []
    for turn in turns:
        role = "user" if turn["speaker"] == "parent" else "assistant"
        if out and out[-1]["role"] == role:
            out[-1]["content"][0]["text"] += "\n" + turn["text"]
        elif out or role == "user":
            out.append({"role": role, "content": [{"text": turn["text"]}]})
    if out and out[-1]["role"] == "user":
        out.append({"role": "assistant", "content": [{"text": "(listening)"}]})
    return out


async def respond(
    parent_id: str,
    text: str,
    *,
    investigating: bool,
    source: str,
) -> tuple[CompanionReply, RunEffects, ConsentGuard]:
    repo = get_repo()
    profile = repo.get_profile(parent_id) or {}
    language = profile.get("language", "hi-IN")
    members = repo.list_members(parent_id)
    roster = ", ".join(f"{m['id']} ({m['name']}, {m.get('relation', '')})" for m in members if m.get("role") == "child")
    pending = consent.pending_rule(parent_id)
    mode_note = (
        "Right now you are checking in because she isn't up at her usual time. Ask gently if she is alright.\n"
        if investigating
        else ""
    )
    pending_note = (
        f"A privacy rule is waiting for her yes/no: \"{pending['description']}\". If her words answer it, set confirms_pending_rule.\n"
        if pending
        else ""
    )
    system = SYSTEM.format(
        name=f"{profile.get('name', 'Aunty')} ({profile['name_hi']} in Hindi)" if profile.get("name_hi") else profile.get("name", "Aunty"),
        lang_rule=_lang_rule(language),
        roster=roster or "none",
        neighbours=", ".join(f"{m['id']} ({m['name']})" for m in members if m.get("role") == "neighbour") or "none",
        now=clock.now().strftime("%A %H:%M"),
        mode_note=mode_note,
        pending_note=pending_note,
        situation=_situation(parent_id),
    )
    turns = repo.recent_turns(parent_id, limit=10)
    # The line she is saying now is already stored; it is the prompt, not part of the history.
    if turns and turns[-1]["speaker"] == "parent" and turns[-1]["text"] == text:
        turns = turns[:-1]
    prompt = text or "(she opened Ally without speaking)"

    effects = RunEffects()
    guard = ConsentGuard(parent_id, requested_by="Ally::companion", context={"tier": 1})
    reply = await structured(
        "companion",
        system,
        prompt,
        CompanionReply,
        tools=TOOLS,
        hooks=[guard],
        invocation_state={
            "principal": ("Parent", parent_id),
            "parent_id": parent_id,
            "language": language,
            "effects": effects,
            "source": source,
        },
        max_turns=4,
        temperature=0.4,
        history=_as_messages(turns),
    )
    return reply, effects, guard
