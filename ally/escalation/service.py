"""Family escalation lifecycle around the workflow in `escalation.machine`.

start → (workflow asks children one by one, then the parent about the neighbour) → reply/stop.
"""

from __future__ import annotations

from typing import Any, Literal

from core import clock
from core.errors import Conflict, Forbidden, NotFound
from core.ids import new_id
from core.log import log
from core.names import coming_hi, display
from notify import phone_call
from escalation import machine
from proactive import channel
from policy.consent import authorize
from store.repo import get_repo

Decision = Literal["accept", "decline", "arrived", "confirm", "deny"]


async def start(parent_id: str, alert: dict[str, Any], severity: str) -> dict[str, Any]:
    repo = get_repo()
    esc_id = new_id()
    if not repo.acquire_escalation_lock(parent_id, esc_id):
        existing = repo.active_escalation_id(parent_id)
        log("escalation_already_active", parent_id=parent_id, esc_id=existing)
        return repo.get_escalation(parent_id, existing) or {"id": existing}
    esc = {
        "id": esc_id,
        "alert_id": alert["id"],
        "alert_created_at": alert["created_at"],
        "severity": severity,
        "status": "starting",
        "token_version": 0,
        "created_at": clock.iso(clock.now()),
        "timeline": [{"at": clock.iso(clock.now()), "event": "started", "severity": severity}],
        "contacted": [],
    }
    repo.put_escalation(parent_id, esc)
    repo.update_alert(parent_id, alert, status="escalating", escalation_id=esc_id, tier=2)
    await machine.start(parent_id, esc_id)
    phone_call.start_if_emergency(parent_id, esc_id, alert)
    return repo.get_escalation(parent_id, esc_id) or esc


async def stop(parent_id: str, reason: str) -> dict[str, Any] | None:
    """Parent is okay: stop asking people, tell anyone already asked."""
    repo = get_repo()
    esc_id = repo.active_escalation_id(parent_id)
    if not esc_id:
        return None
    esc = repo.get_escalation(parent_id, esc_id) or {}
    repo.set_escalation_due(parent_id, esc_id, None)
    repo.append_escalation_event(parent_id, esc_id, {"event": "stopped", "reason": reason})
    repo.expire_pending_messages(parent_id, f"esc#{esc_id}#ask#")
    repo.update_escalation(parent_id, esc_id, status="stopped", awaiting=None, current_contact=None)
    profile = repo.get_profile(parent_id) or {}
    for member_id in esc.get("contacted", []):
        await channel.post(
            parent_id,
            audience=member_id,
            kind="all_clear",
            body=f"{profile.get('name', 'Aunty')} says she's okay. No need to go.",
            related_id=f"esc#{esc_id}#allclear#{member_id}",
        )
    repo.release_escalation_lock(parent_id, esc_id)
    return repo.get_escalation(parent_id, esc_id)


async def reply(
    parent_id: str,
    esc_id: str,
    *,
    responder: str,
    decision: Decision,
    token_version: int | None = None,
    eta_min: int | None = None,
) -> dict[str, Any]:
    """A child (accept/decline/arrived) or the parent (confirm/deny neighbour) answers."""
    repo = get_repo()
    esc = repo.get_escalation(parent_id, esc_id)
    if not esc:
        raise NotFound("That request no longer exists.")

    if esc.get("status") == "accepted":
        # The helper updating their own estimate answers "still coming?".
        if decision == "accept" and responder == esc.get("responder") and eta_min:
            repo.append_escalation_event(parent_id, esc_id, {"event": "new_eta", "by": responder})
            _set_eta(parent_id, esc_id, eta_min)
            repo.update_escalation(parent_id, esc_id, overdue_asked=False)
            return repo.get_escalation(parent_id, esc_id) or esc
        # Overdue: someone else was asked too, and the first to say yes takes over.
        if responder in (esc.get("backup") or []) and decision in ("accept", "decline"):
            repo.append_escalation_event(parent_id, esc_id, {"event": "reply", "by": responder, "decision": decision, "backup": True})
            left = [m for m in esc["backup"] if m != responder]
            repo.update_escalation(parent_id, esc_id, backup=left or ["-"])
            if decision == "accept":
                await _take_over(parent_id, esc, responder, eta_min)
            return repo.get_escalation(parent_id, esc_id) or esc

    if decision == "arrived":
        if esc.get("responder") not in (responder,) and responder != esc.get("first_responder"):
            raise Forbidden("Only the person who said they'd go can mark arrival.")
        return await _arrived(parent_id, esc)

    if responder in (esc.get("parallel") or []) and esc.get("current_contact") != responder:
        if esc.get("status") not in ("asking", "asking_parent", "asking_neighbour", "running"):
            raise Conflict("Someone else is already going.")
        repo.append_escalation_event(parent_id, esc_id, {"event": "reply", "by": responder, "decision": decision, "parallel": True})
        if decision == "accept":
            await machine.parallel_accept(parent_id, esc_id)
            _set_eta(parent_id, esc_id, eta_min)
        else:
            repo.update_escalation(parent_id, esc_id, parallel=[p for p in esc.get("parallel", []) if p != responder])
        return repo.get_escalation(parent_id, esc_id) or esc

    if esc.get("current_contact") != responder or esc.get("status") not in ("asking", "asking_parent", "asking_neighbour"):
        raise Conflict("Suraksha has already asked someone else.")
    version = int(esc.get("token_version", 0)) if token_version is None else token_version
    if repo.consume_escalation_token(parent_id, esc_id, version) is None:
        raise Conflict("Suraksha has already asked someone else.")
    repo.append_escalation_event(parent_id, esc_id, {"event": "reply", "by": responder, "decision": decision})
    await machine.resume(parent_id, esc_id, decision)
    if decision == "accept":
        _set_eta(parent_id, esc_id, eta_min)
    return repo.get_escalation(parent_id, esc_id) or esc


async def ask_backups(parent_id: str, esc_id: str) -> list[str]:
    """The helper is well past their estimate: ask the other children, and the neighbour she
    pre-approved, as well. The first helper is not stood down."""
    repo = get_repo()
    esc = repo.get_escalation(parent_id, esc_id) or {}
    profile = repo.get_profile(parent_id) or {}
    name = profile.get("name", "Aunty")
    alert = repo.get_alert(parent_id, esc.get("alert_id") or "") or {}
    consented = None if alert.get("help_pressed") else profile.get("fall_preconsent_neighbour")
    asked: list[str] = []
    for member in repo.list_members(parent_id):
        child = member.get("role") == "child"
        if member["id"] == esc.get("responder") or not (child or member["id"] == consented):
            continue
        decision = authorize(
            parent_id,
            principal=("Family" if child else "Neighbour", member["id"]),
            action="notify_member" if child else "contact_neighbour",
            topic="safety",
            requested_by="Ally::coordinator",
            context={"tier": 2, **({} if child else {"fall_preconsent": True, "reason": "fall"})},
            summary=f"Helper overdue: ask {member['name']} to check on {name}",
        )
        if not decision.allowed:
            continue
        await channel.post(
            parent_id,
            audience=member["id"],
            kind="escalation_ask",
            title=f"Can you check on {name}?",
            body=f"The person going to {name} hasn't arrived yet. Can you check on her too?",
            related_id=f"esc#{esc_id}#backup#{member['id']}",
            data={"esc_id": esc_id},
        )
        asked.append(member["id"])
    repo.update_escalation(parent_id, esc_id, backup=asked or ["-"])
    repo.append_escalation_event(parent_id, esc_id, {"event": "asked_backups", "member": ", ".join(asked)})
    return asked


async def _take_over(parent_id: str, esc: dict[str, Any], responder: str, eta_min: int | None) -> None:
    repo = get_repo()
    esc_id = esc["id"]
    repo.update_escalation(
        parent_id, esc_id, responder=responder, first_responder=esc.get("responder"),
        eta_min=None, eta_at=None, overdue_asked=False,
    )
    _set_eta(parent_id, esc_id, eta_min)
    member = repo.get_member(parent_id, responder) or {"name": responder}
    hi = (repo.get_profile(parent_id) or {}).get("language") == "hi-IN"
    await channel.post(
        parent_id,
        audience="parent",
        kind="escalation_update",
        body=f"{display(member, 'hi-IN')} भी {coming_hi(member)}।" if hi else f"{member['name']} is on the way too.",
        related_id=f"esc#{esc_id}#takeover#{responder}",
    )


def _set_eta(parent_id: str, esc_id: str, eta_min: int | None) -> None:
    """The helper's own estimate, used by the stay loop. Never invented: no minutes, no ETA."""
    if eta_min and eta_min > 0:
        from datetime import timedelta

        get_repo().update_escalation(
            parent_id, esc_id, eta_min=int(eta_min), eta_at=clock.iso(clock.now() + timedelta(minutes=int(eta_min)))
        )


async def _arrived(parent_id: str, esc: dict[str, Any]) -> dict[str, Any]:
    repo = get_repo()
    esc_id = esc["id"]
    repo.append_escalation_event(parent_id, esc_id, {"event": "arrived", "by": esc.get("responder")})
    repo.update_escalation(parent_id, esc_id, status="resolved", resolved_at=clock.iso(clock.now()))
    alert = repo.get_alert(parent_id, esc["alert_id"])
    if alert:
        repo.update_alert(parent_id, alert, status="resolved", resolved_by=esc.get("responder"))
    member = repo.get_member(parent_id, esc.get("responder", "")) or {}
    profile = repo.get_profile(parent_id) or {}
    hi = profile.get("language") == "hi-IN"
    await channel.post(
        parent_id,
        audience="parent",
        kind="escalation_update",
        body=(
            f"{display(member, 'hi-IN', 'आपका परिवार')} {coming_hi(member, arrived=True)}।" if hi else f"{member.get('name', 'Family')} is here now."
        ),
        related_id=f"esc#{esc_id}#arrived",
    )
    repo.release_escalation_lock(parent_id, esc_id)
    return repo.get_escalation(parent_id, esc_id) or esc


def view(parent_id: str, esc_id: str) -> dict[str, Any]:
    esc = get_repo().get_escalation(parent_id, esc_id, consistent=False)
    if not esc:
        raise NotFound("That request no longer exists.")
    return {k: v for k, v in esc.items() if k not in ("machine",)}
