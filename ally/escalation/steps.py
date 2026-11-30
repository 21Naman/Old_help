"""Step handlers for the FamilyEscalation workflow (driven by `escalation.machine`).

Every contact goes through Cedar first. Asking steps mark the escalation as `awaiting` and return
immediately; a reply or the sweep's timeout resumes the workflow.
"""

from __future__ import annotations

from typing import Any

from core import clock
from core.log import log
from core.names import coming_hi, display
from escalation import handoff, tokens
from policy.consent import authorize
from proactive import channel
from store.repo import get_repo


def _ctx(esc: dict[str, Any], **extra: Any) -> dict[str, Any]:
    return {"severity": esc.get("severity", "high"), "tier": 2, **extra}


async def init(event: dict[str, Any]) -> dict[str, Any]:
    repo = get_repo()
    parent_id, esc_id = event["parent_id"], event["esc_id"]
    members = repo.list_members(parent_id)
    esc = repo.get_escalation(parent_id, esc_id) or {}
    alert = repo.get_alert(parent_id, esc.get("alert_id", "")) or {}
    profile = repo.get_profile(parent_id) or {}
    is_fall = alert.get("kind") == "fall"
    kids = [m for m in members if m.get("role") == "child"]
    if is_fall:
        # For a fall, the child who can actually reach her goes first (same city), then family order.
        city = (profile.get("city") or "").strip().lower()
        kids.sort(key=lambda m: (not (city and (m.get("city") or "").strip().lower() == city), m.get("order", 99)))
    children = [m["id"] for m in kids]
    # Her advance consent covers falls only, not a Help press.
    neighbour = profile.get("fall_preconsent_neighbour") if is_fall and not alert.get("help_pressed") else None
    repo.append_escalation_event(parent_id, esc_id, {"event": "plan", "children": children, "parallel_neighbour": neighbour})
    return {
        "parent_id": parent_id, "esc_id": esc_id, "contacts": children, "index": 0, "count": len(children),
        "parallel_neighbour": neighbour,
    }


async def ask_neighbour_in_parallel(event: dict[str, Any]) -> dict[str, Any]:
    """Fall + Aunty's prior consent: ask the neighbour now, alongside the first child (bible v5 L6)."""
    repo = get_repo()
    parent_id, esc_id, neighbour_id = event["parent_id"], event["esc_id"], event["neighbour_id"]
    esc = repo.get_escalation(parent_id, esc_id) or {}
    neighbour = repo.get_member(parent_id, neighbour_id)
    profile = repo.get_profile(parent_id) or {}
    name = profile.get("name", "Aunty")
    if not neighbour:
        return {"asked": False}
    decision = authorize(
        parent_id,
        principal=("Neighbour", neighbour_id),
        action="contact_neighbour",
        topic="safety",
        requested_by="Ally::coordinator",
        context=_ctx(esc, parent_confirmed=False, escalation_timed_out=False, fall_preconsent=True, reason="fall"),
        summary=f"Ask {neighbour['name']} to check on {name} (agreed in advance for falls)",
    )
    if not decision.allowed:
        return {"asked": False}
    await channel.post(
        parent_id,
        audience=neighbour_id,
        kind="escalation_ask",
        title=f"Could you check on {name}?",
        body=f"{name} may have fallen and can't get up. You're closest. Can you go over now?",
        related_id=f"esc#{esc_id}#ask#{neighbour_id}#parallel",
        data={"esc_id": esc_id},
        push_extra={
            "esc_id": esc_id,
            "reply_token": tokens.sign(parent_id, esc_id, neighbour_id, -1),
            "actions": ["accept", "decline"],
        },
    )
    repo.update_escalation(
        parent_id, esc_id, neighbour_id=neighbour_id, parallel=[neighbour_id],
        contacted=sorted({*esc.get("contacted", []), neighbour_id}),
    )
    repo.append_escalation_event(parent_id, esc_id, {"event": "asked_parallel", "member": neighbour_id})
    return {"asked": True}


async def ask_contact(event: dict[str, Any]) -> dict[str, Any]:
    repo = get_repo()
    parent_id, esc_id, index = event["parent_id"], event["esc_id"], int(event["index"])
    member_id = event["contacts"][index]
    esc = repo.get_escalation(parent_id, esc_id) or {}
    member = repo.get_member(parent_id, member_id) or {"id": member_id, "name": member_id}
    profile = repo.get_profile(parent_id) or {}
    name = profile.get("name", "Aunty")

    decision = authorize(
        parent_id,
        principal=("Family", member_id),
        action="notify_member",
        topic="safety",
        requested_by="Ally::coordinator",
        context=_ctx(esc),
        summary=f"Ask {member['name']} to check on {name}",
    )
    version = int(esc.get("token_version", 0)) + 1
    repo.update_escalation(
        parent_id,
        esc_id,
        status="asking",
        current_contact=member_id,
        awaiting=True,
        token_version=version,
        contacted=sorted({*esc.get("contacted", []), member_id}),
    )
    if not decision.allowed:
        # Not allowed to ask this person: the workflow moves straight on.
        repo.update_escalation(parent_id, esc_id, awaiting=None, token_version=version + 1)
        return {"asked": False}

    reply_token = tokens.sign(parent_id, esc_id, member_id, version)
    alert = repo.get_alert(parent_id, esc.get("alert_id", "")) or {}
    reasons = (alert.get("judgment") or {}).get("reasons") or []
    if reasons and not handoff.shares_health(parent_id, member_id, esc.get("severity") or "medium"):
        reasons = []
    body = f"{name} may need you. " + (reasons[0] if reasons else "Suraksha couldn't confirm she's okay.") + " Can you check on her?"
    if alert.get("help_pressed"):
        body = f"{name} pressed Help. Can you check on her?"
    await channel.post(
        parent_id,
        audience=member_id,
        kind="escalation_ask",
        title=f"Can you check on {name}?",
        body=body,
        related_id=f"esc#{esc_id}#ask#{member_id}#{version}",
        data={"esc_id": esc_id},
        push_extra={"esc_id": esc_id, "reply_token": reply_token, "actions": ["accept", "decline"]},
    )
    repo.append_escalation_event(parent_id, esc_id, {"event": "asked", "member": member_id})
    return {"asked": True}


async def next_contact(event: dict[str, Any]) -> dict[str, Any]:
    repo = get_repo()
    parent_id, esc_id, index = event["parent_id"], event["esc_id"], int(event["index"])
    member_id = event["contacts"][index]
    outcome = (event.get("reply") or {}).get("decision", "timeout")
    repo.append_escalation_event(parent_id, esc_id, {"event": outcome, "member": member_id})
    esc = repo.get_escalation(parent_id, esc_id) or {}
    repo.update_escalation(
        parent_id, esc_id, awaiting=None, current_contact=None, token_version=int(esc.get("token_version", 0)) + 1
    )
    return {"index": index + 1}


async def accepted(event: dict[str, Any]) -> dict[str, Any]:
    repo = get_repo()
    parent_id, esc_id, index = event["parent_id"], event["esc_id"], int(event["index"])
    member_id = event["contacts"][index]
    esc = repo.get_escalation(parent_id, esc_id) or {}
    member = repo.get_member(parent_id, member_id) or {"name": member_id}
    profile = repo.get_profile(parent_id) or {}
    hi = profile.get("language") == "hi-IN"
    repo.update_escalation(parent_id, esc_id, status="accepted", responder=member_id, current_contact=None)
    repo.append_escalation_event(parent_id, esc_id, {"event": "accepted", "member": member_id})
    await channel.post(
        parent_id,
        audience="parent",
        kind="escalation_update",
        body=(
            f"{display(member, 'hi-IN')} आपसे मिलने {coming_hi(member)}।" if hi else f"{member['name']} is on the way to see you."
        ),
        related_id=f"esc#{esc_id}#accepted",
    )
    repo.expire_pending_messages(parent_id, f"esc#{esc_id}#ask#")
    for other in esc.get("contacted", []):
        if other != member_id:
            await channel.post(
                parent_id,
                audience=other,
                kind="escalation_update",
                body=f"{member['name']} is going to check on {profile.get('name', 'Aunty')}.",
                related_id=f"esc#{esc_id}#covered#{other}",
            )
    return {"accepted": True}


async def pick_neighbour(event: dict[str, Any]) -> dict[str, Any]:
    repo = get_repo()
    parent_id, esc_id = event["parent_id"], event["esc_id"]
    neighbour = next((m for m in repo.list_members(parent_id) if m.get("role") == "neighbour"), None)
    esc = repo.get_escalation(parent_id, esc_id) or {}
    # Someone already asked in parallel is still being waited on; don't ask them twice.
    if not neighbour:
        return {"picked": False}
    repo.update_escalation(parent_id, esc_id, neighbour_id=neighbour["id"], token_version=int(esc.get("token_version", 0)) + 1)
    return {"picked": True}


async def ask_parent_neighbour(event: dict[str, Any]) -> dict[str, Any]:
    repo = get_repo()
    parent_id, esc_id = event["parent_id"], event["esc_id"]
    neighbours = [m for m in repo.list_members(parent_id) if m.get("role") == "neighbour"]
    esc = repo.get_escalation(parent_id, esc_id) or {}
    version = int(esc.get("token_version", 0)) + 1
    if not neighbours:
        repo.update_escalation(parent_id, esc_id, token_version=version)
        return {"asked": False}
    neighbour = neighbours[0]
    profile = repo.get_profile(parent_id) or {}
    hi = profile.get("language") == "hi-IN"
    repo.update_escalation(
        parent_id,
        esc_id,
        status="asking_parent",
        current_contact="parent",
        neighbour_id=neighbour["id"],
        awaiting=True,
        token_version=version,
    )
    body = (
        f"आपके बच्चों से संपर्क नहीं हो पाया। क्या मैं {display(neighbour, 'hi-IN')} को आपके पास आने के लिए कहूँ?"
        if hi
        else f"I couldn't reach your children. Shall I ask {neighbour['name']} to come and see you?"
    )
    await channel.post(
        parent_id,
        audience="parent",
        kind="neighbour_question",
        body=body,
        related_id=f"esc#{esc_id}#neighbour_q",
        data={"esc_id": esc_id, "neighbour_id": neighbour["id"], "neighbour_name": neighbour["name"]},
    )
    repo.append_escalation_event(parent_id, esc_id, {"event": "asked_parent_about_neighbour"})
    return {"asked": True}


async def contact_neighbour(event: dict[str, Any]) -> dict[str, Any]:
    repo = get_repo()
    parent_id, esc_id = event["parent_id"], event["esc_id"]
    reply = (event.get("reply") or {}).get("decision", "timeout")
    esc = repo.get_escalation(parent_id, esc_id) or {}
    repo.update_escalation(parent_id, esc_id, awaiting=None, current_contact=None)
    repo.append_escalation_event(parent_id, esc_id, {"event": f"parent_{reply}"})
    neighbour_id = esc.get("neighbour_id")
    if not neighbour_id or reply in ("deny", "no_neighbour"):
        return {"contacted": False}
    neighbour = repo.get_member(parent_id, neighbour_id) or {"name": neighbour_id}
    profile = repo.get_profile(parent_id) or {}
    decision = authorize(
        parent_id,
        principal=("Neighbour", neighbour_id),
        action="contact_neighbour",
        topic="safety",
        requested_by="Ally::coordinator",
        context=_ctx(esc, parent_confirmed=reply == "confirm", escalation_timed_out=reply in ("timeout", "family_unavailable")),
        summary=f"Ask {neighbour['name']} to check on {profile.get('name', 'Aunty')}",
    )
    if not decision.allowed:
        return {"contacted": False}
    version = int(esc.get("token_version", 0)) + 1
    await channel.post(
        parent_id,
        audience=neighbour_id,
        kind="escalation_ask",
        title=f"Could you check on {profile.get('name', 'Aunty')}?",
        body=f"Her family couldn't be reached. Could you look in on {profile.get('name', 'Aunty')}?",
        related_id=f"esc#{esc_id}#neighbour",
        data={"esc_id": esc_id},
        push_extra={
            "esc_id": esc_id,
            "reply_token": tokens.sign(parent_id, esc_id, neighbour_id, version),
            "actions": ["accept", "decline"],
        },
    )
    repo.update_escalation(
        parent_id,
        esc_id,
        status="asking_neighbour",
        current_contact=neighbour_id,
        awaiting=True,
        token_version=version,
        contacted=sorted({*esc.get("contacted", []), neighbour_id}),
    )
    repo.append_escalation_event(parent_id, esc_id, {"event": "neighbour_contacted", "member": neighbour_id})
    return {"contacted": True}


async def neighbour_accepted(event: dict[str, Any]) -> dict[str, Any]:
    repo = get_repo()
    parent_id, esc_id = event["parent_id"], event["esc_id"]
    esc = repo.get_escalation(parent_id, esc_id) or {}
    neighbour_id = esc.get("neighbour_id", "")
    member = repo.get_member(parent_id, neighbour_id) or {"name": neighbour_id}
    profile = repo.get_profile(parent_id) or {}
    hi = profile.get("language") == "hi-IN"
    repo.update_escalation(parent_id, esc_id, status="accepted", responder=neighbour_id, current_contact=None)
    repo.append_escalation_event(parent_id, esc_id, {"event": "accepted", "member": neighbour_id})
    await channel.post(
        parent_id,
        audience="parent",
        kind="escalation_update",
        body=f"{display(member, 'hi-IN')} आपसे मिलने {coming_hi(member)}।" if hi else f"{member['name']} is on the way to see you.",
        related_id=f"esc#{esc_id}#accepted",
    )
    for other in esc.get("contacted", []):
        if other != neighbour_id:
            await channel.post(
                parent_id,
                audience=other,
                kind="escalation_update",
                body=f"{member['name']} is going to check on {profile.get('name', 'Aunty')}.",
                related_id=f"esc#{esc_id}#covered#{other}",
            )
    return {"accepted": True}


async def notify_all(event: dict[str, Any]) -> dict[str, Any]:
    """Nobody confirmed (or something failed): every child gets a clear, calm message."""
    repo = get_repo()
    parent_id, esc_id = event["parent_id"], event["esc_id"]
    profile = repo.get_profile(parent_id) or {}
    name = profile.get("name", "Aunty")
    esc = repo.get_escalation(parent_id, esc_id) or {}
    children = [m for m in repo.list_members(parent_id) if m.get("role") == "child"]
    for child in children:
        authorize(
            parent_id,
            principal=("Family", child["id"]),
            action="notify_member",
            topic="safety",
            requested_by="Ally::coordinator",
            context=_ctx(esc),
            summary=f"Tell {child['name']} no one has confirmed",
        )
        await channel.post(
            parent_id,
            audience=child["id"],
            kind="escalation_update",
            title=f"Please check on {name}",
            body=f"No one has confirmed they can check on {name}. Please call her or someone nearby. If it's urgent, call 112.",
            related_id=f"esc#{esc_id}#all#{child['id']}",
            data={"esc_id": esc_id},
        )
    repo.update_escalation(parent_id, esc_id, contacted=sorted({*esc.get("contacted", []), *(c["id"] for c in children)}))
    repo.append_escalation_event(parent_id, esc_id, {"event": "notified_all", "reason": event.get("reason", "no_response")})
    return {"notified": len(children)}


async def finish(event: dict[str, Any]) -> dict[str, Any]:
    repo = get_repo()
    parent_id, esc_id = event["parent_id"], event["esc_id"]
    esc = repo.get_escalation(parent_id, esc_id) or {}
    if esc.get("status") not in ("accepted", "resolved", "stopped"):
        repo.update_escalation(parent_id, esc_id, status="closed", closed_at=clock.iso(clock.now()), awaiting=None)
        repo.set_escalation_due(parent_id, esc_id, None)
        repo.release_escalation_lock(parent_id, esc_id)
    return {"done": True}


async def failsafe(event: dict[str, Any]) -> dict[str, Any]:
    log("escalation_failsafe", payload=event)
    await notify_all({**event, "reason": "workflow_error"})
    get_repo().update_escalation(event["parent_id"], event["esc_id"], status="failed", awaiting=None)
    get_repo().set_escalation_due(event["parent_id"], event["esc_id"], None)
    get_repo().release_escalation_lock(event["parent_id"], event["esc_id"])
    return {"failsafe": True}

