import time

from ..data.repositories import zip_from_address
from ..guardrails.injection import scan_texts
from ..guardrails.pii import redact_pii
from ..tools.gateway import ToolGateway
from .preprocessing import consolidate_event, deduplicate_rows, is_routine_noise
from .state import PipelineState, project_into, validate_update
from delivery_copilot.graph import state


def make_preprocessor(tools: ToolGateway):
    def node(state: PipelineState) -> dict:
        view = project_into(state, "preprocessor")
        rows = view.get("raw_rows") or []
        if not rows:
            raise ValueError("No delivery rows provided")

        trajectory: list[str] = []
        unique = deduplicate_rows(rows)
        trajectory.append(f"preprocessor: {len(rows)} raw rows -> {len(unique)} after dedup")
        event = consolidate_event(unique, rows)

        # Scan the RAW text first, then redact what the LLM will see.
        injection = scan_texts([r.get("status_description") for r in rows])
        event["status_description"] = redact_pii(event["status_description"])
        event["prior_attempt_notes"] = [redact_pii(n) for n in event["prior_attempt_notes"]]

        base = {
            "consolidated_event": event,
            "customer_profile": {}, "locker_availability": [], "playbook_context": [],
            "escalation_signals": {}, "noise_override": False, "guardrail_triggered": False,
            "injection_matches": [], "resolution_revision_count": 0, "critic_feedback": "",
            "escalated": False, "start_time": time.time(), "next_agent": "orchestrator",
        }

        if injection.detected:
            trajectory.append(f"preprocessor: guardrail triggered ({', '.join(injection.matches)})")
            return validate_update("preprocessor", {
                **base, "guardrail_triggered": True, "injection_matches": injection.matches,
                "escalated": True,
                "tool_calls_log": ["GUARDRAIL: injection detected in delivery input"],
                "trajectory_log": trajectory,
            })

        if is_routine_noise(event):
            trajectory.append(f"preprocessor: {event['status_code']} is routine, skipping tools")
            return validate_update("preprocessor", {
                **base, "noise_override": True,
                "tool_calls_log": ["PREPROCESSOR: noise guardrail, routine status"],
                "trajectory_log": trajectory,
            })

        tool_log: list[str] = []
        escalated = False

        profile = tools.lookup_customer_profile(event["customer_id"])
        tool_log.append("TOOL: lookup_customer_profile")
        if profile is None:
            profile, escalated = {}, True
            trajectory.append("preprocessor: customer profile not found, escalating")

        zip_code = zip_from_address(event["delivery_address"])
        lockers = tools.check_locker_availability(zip_code, event["package_size"]) if zip_code else []
        tool_log.append("TOOL: check_locker_availability")

        query = f"{event['status_code']} {event['package_type']} {event['status_description'][:100]}"
        retrieved = tools.search_playbook(query)
        tool_log.append("TOOL: search_playbook")
        playbook = [c for c in retrieved if not scan_texts([c.get("content")]).detected]
        if len(playbook) < len(retrieved):
            escalated = True
            trajectory.append(
                f"preprocessor: dropped {len(retrieved) - len(playbook)} playbook chunk(s) "
                "flagged as possible injection, escalating")

        signals = tools.check_escalation_rules(
            customer_tier=profile.get("tier", "STANDARD"),
            exceptions_last_90d=profile.get("exceptions_last_90d", 0),
            attempt_number=event["attempt_number"],
            package_type=event["package_type"],
            status_code=event["status_code"],
            status_description=event["status_description"],
        )
        tool_log.append("TOOL: check_escalation_rules")
        trajectory.append("preprocessor: context assembled")

        return validate_update("preprocessor", {
            **base, "customer_profile": profile, "locker_availability": lockers,
            "playbook_context": playbook, "escalation_signals": signals,
            "escalated": escalated, "tool_calls_log": tool_log, "trajectory_log": trajectory,
        })

    return node


def orchestrator_node(state: PipelineState) -> dict:
    """Deterministic router. The rule engine's automatic triggers cannot be overridden by an LLM."""
    view = project_into(state, "orchestrator")
    resolution = view.get("resolution_output") or {}
    critic = view.get("critic_resolution_output") or {}

    def go(next_agent: str, log: str | None = None, **extra) -> dict:
        update = {"next_agent": next_agent, **extra}
        if log:
            update["trajectory_log"] = [log]
        return validate_update("orchestrator", update)

    if view.get("guardrail_triggered"):
        return go("finalize", "orchestrator: guardrail triggered, forcing escalation",
                  resolution_output={
                      "is_exception": "YES", "resolution": "RESCHEDULE",
                      "rationale": "Input flagged by guardrail (possible prompt injection). "
                                   "Defaulting to RESCHEDULE with forced escalation for human review."},
                  escalated=True)

    if view.get("noise_override") and not resolution:
        status = view.get("consolidated_event", {}).get("status_code")
        return go("finalize", "orchestrator: routine event, skipping agents",
                  resolution_output={
                      "is_exception": "NO", "resolution": "N/A",
                      "rationale": f"Status {status} with routine description; no anomaly indicators."})

    if not resolution:
        return go("resolution_agent")
    if not critic:
        return go("critic_resolution")

    if critic.get("decision") == "REVISE":
        count, limit = view.get("resolution_revision_count", 0), view.get("max_loops", 2)
        if count <= limit:
            return go("resolution_agent", f"orchestrator: REVISE loop {count}/{limit}",
                      resolution_output={}, critic_resolution_output={})
        nxt = "communication_agent" if resolution.get("is_exception") == "YES" else "finalize"
        return go(nxt, "orchestrator: max revision loops reached, forcing ESCALATE",
                  escalated=True,
                  critic_resolution_output={
                      "decision": "ESCALATE",
                      "rationale": "Max revision loops reached. Accepting current resolution with escalation."})

    if resolution.get("is_exception") == "NO":
        return go("finalize", "orchestrator: not an exception, skipping to finalize")

    if not view.get("communication_output"):
        signals = view.get("escalation_signals") or {}
        automatic = [t for t in signals.get("triggers", []) if t.startswith("AUTOMATIC")]
        if automatic:
            return go("communication_agent",
                      f"orchestrator: forced escalation from rule engine: {automatic}", escalated=True)
        return go("communication_agent")
    if not view.get("critic_communication_output"):
        return go("critic_communication")
    return go("finalize")


def finalize_node(state: PipelineState) -> dict:
    view = project_into(state, "finalize")
    if view.get("guardrail_triggered"):
        final = {
            "shipment_id": view.get("shipment_id"), "is_exception": "BLOCKED",
            "resolution": "ESCALATED", "escalated": True, "tone": "N/A",
            "message": "This shipment was flagged by the input guardrail and requires human review.",
            "revision_count": 0, "guardrail_blocked": True,
        }
    else:
        resolution = view.get("resolution_output") or {}
        comm = view.get("communication_output") or {}
        final = {
            "shipment_id": view.get("shipment_id"),
            "is_exception": resolution.get("is_exception", "ERROR"),
            "resolution": resolution.get("resolution", "ERROR"),
            "escalated": bool(view.get("escalated")),
            "tone": comm.get("tone_label", "N/A"),
            "message": comm.get("communication_message", ""),  # still holds the {customer_name} placeholder
            "revision_count": view.get("resolution_revision_count", 0),
            "guardrail_blocked": False,
            "message_status": ("NEEDS_REVIEW"
                if view.get("escalated") or
                (view.get("critic_communication_output") or {}).get("decision") == "ESCALATE"
                else "READY"),
        }
    
    start = view.get("start_time")
    latency = time.time() - start if start else 0.0
    return validate_update("finalize", {
        "final_actions": [final], "latency_sec": latency, "next_agent": "END",
        "trajectory_log": [f"finalize: is_exception={final['is_exception']}, "
                           f"resolution={final['resolution']}, escalated={final['escalated']}, "
                           f"latency={latency:.3f}s"],
    })