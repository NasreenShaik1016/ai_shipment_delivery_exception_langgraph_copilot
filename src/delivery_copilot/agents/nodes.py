"""Agent nodes. Each returns a partial state update, checked against its access rules.

Log fields hold only NEW entries; the graph step makes them append-only.
"""
import json
from typing import Callable

from ..graph.state import PipelineState, project_into, validate_update
from .prompts import (
    COMMUNICATION_AGENT_SYSTEM_PROMPT, CRITIC_COMMUNICATION_SYSTEM_PROMPT,
    CRITIC_RESOLUTION_SYSTEM_PROMPT, RESOLUTION_AGENT_SYSTEM_PROMPT,
)
from .runner import StructuredRunner, call_with_retries
from .schemas import (
    CommunicationOutput, CriticCommunicationOutput, CriticResolutionOutput, ResolutionOutput,
)

NAME_TOKEN = "{customer_name}"
Node = Callable[[PipelineState], dict]


def _dump(value) -> str:
    return json.dumps(value, indent=2, default=str)


def format_playbook_context(playbook: list[dict]) -> str:
    return "\n\n---\n\n".join(f"[Page {c.get('page')}] {c.get('content', '')}" for c in playbook)


def tone_for_tier(tier: str | None) -> str:
    return "FORMAL" if str(tier or "STANDARD").upper() in {"VIP", "PREMIUM"} else "CASUAL"


def render_message(template: str, customer_name: str | None) -> str:
    """Fill in the customer's first name at send time. The LLM never sees the name."""
    first = (customer_name or "").strip().split(" ")[0] or "there"
    return template.replace(NAME_TOKEN, first)


def make_resolution_agent(runner: StructuredRunner, retries: int = 3) -> Node:
    def node(state: PipelineState) -> dict:
        view = project_into(state, "resolution_agent")
        feedback = view.get("critic_feedback", "")
        section = (f"PREVIOUS ATTEMPT WAS REJECTED. Critic feedback:\n{feedback}\nRevise your decision."
                   if feedback else "")
        system = RESOLUTION_AGENT_SYSTEM_PROMPT.replace("{critic_feedback}", section)
        user = (
            f"DELIVERY EVENT:\n{_dump(view.get('consolidated_event', {}))}\n\n"
            f"CUSTOMER PROFILE (redacted):\n{_dump(view.get('customer_profile', {}))}\n\n"
            f"LOCKER AVAILABILITY:\n{_dump(view.get('locker_availability', []))}\n\n"
            f"ESCALATION SIGNALS:\n{_dump(view.get('escalation_signals', {}))}\n\n"
            f"RELEVANT PLAYBOOK SECTIONS:\n{format_playbook_context(view.get('playbook_context', []))}"
        )
        previous = view.get("resolution_output")
        if feedback and previous:
            user += f"\n\nYOUR PREVIOUS DECISION (rejected):\n{_dump(previous)}"
        result, errors = call_with_retries(runner, ResolutionOutput, system, user, retries)
        trajectory = [f"resolution_agent: failed {e}, retrying" for e in errors]
        update: dict = {"tool_calls_log": ["AGENT: resolution_agent invoked"], "next_agent": "orchestrator"}
        if result is None:
            result = ResolutionOutput(
                is_exception="YES", resolution="RESCHEDULE",
                rationale=f"Resolution agent failed after {retries} attempts. "
                          "Defaulting to RESCHEDULE with escalation for human review.")
            update["escalated"] = True
            trajectory.append("resolution_agent: all retries exhausted, defaulting to RESCHEDULE with escalation")
        update["resolution_output"] = result.model_dump()
        trajectory.append(
            f"resolution_agent: is_exception={result.is_exception}, resolution={result.resolution}")
        update["trajectory_log"] = trajectory
        return validate_update("resolution_agent", update)

    return node


def make_critic_resolution(runner: StructuredRunner, retries: int = 3) -> Node:
    def node(state: PipelineState) -> dict:
        view = project_into(state, "critic_resolution")
        if view.get("escalated"):  # already going to a human, nothing to review
            return validate_update("critic_resolution", {
        "critic_resolution_output": CriticResolutionOutput(
            decision="ESCALATE", rationale="Already escalated.").model_dump(),
        "next_agent": "orchestrator",
        "trajectory_log": ["critic_resolution: skipped, already escalated"],
    })
        user = (
            f"DELIVERY EVENT:\n{_dump(view.get('consolidated_event', {}))}\n\n"
            f"CUSTOMER PROFILE:\n{_dump(view.get('customer_profile', {}))}\n\n"
            f"LOCKER AVAILABILITY:\n{_dump(view.get('locker_availability', []))}\n\n"
            f"ESCALATION SIGNALS:\n{_dump(view.get('escalation_signals', {}))}\n\n"
            f"PLAYBOOK CONTEXT:\n{format_playbook_context(view.get('playbook_context', []))}\n\n"
            f"RESOLUTION AGENT OUTPUT:\n{_dump(view.get('resolution_output', {}))}"
        )
        result, errors = call_with_retries(runner, CriticResolutionOutput, CRITIC_RESOLUTION_SYSTEM_PROMPT, user, retries)
        trajectory = [f"critic_resolution: failed {e}, retrying" for e in errors]
        update: dict = {"tool_calls_log": ["AGENT: critic_resolution invoked"], "next_agent": "orchestrator"}
        if result is None:  # fail safe: a broken critic must not wave a decision through
            result = CriticResolutionOutput(
                decision="ESCALATE", rationale="Critic unavailable after retries; escalating for human review.")
            trajectory.append("critic_resolution: critic unavailable, escalating")
        update["critic_resolution_output"] = result.model_dump()
        if result.decision == "ESCALATE":
            update["escalated"] = True
        if result.decision == "REVISE":
            update["resolution_revision_count"] = view.get("resolution_revision_count", 0) + 1
            update["critic_feedback"] = result.rationale
        trajectory.append(f"critic_resolution: decision={result.decision}, reason={result.rationale}")
        update["trajectory_log"] = trajectory
        return validate_update("critic_resolution", update)

    return node


def make_communication_agent(runner: StructuredRunner, retries: int = 3) -> Node:
    def node(state: PipelineState) -> dict:
        view = project_into(state, "communication_agent")
        profile = view.get("customer_profile", {})
        event = view.get("consolidated_event", {})
        resolution = view.get("resolution_output", {})
        expected_tone = tone_for_tier(profile.get("tier"))

        locker_info = ""
        if resolution.get("resolution") == "REROUTE_TO_LOCKER":
            eligible = next((l for l in view.get("locker_availability", []) if l.get("eligible")), None)
            if eligible:
                locker_info = f"\nLOCKER FOR REROUTE:\n{_dump(eligible)}"
        context = {
            "customer_name_placeholder": NAME_TOKEN,
            "customer_tier": profile.get("tier"),
            "preferred_channel": profile.get("preferred_channel"),
            "active_credit": profile.get("active_credit", 0),
            "exception_type": event.get("status_code"),
            "package_type": event.get("package_type"),
            "resolution": resolution.get("resolution"),
            "resolution_rationale": resolution.get("rationale"),
        }  # the raw driver note is deliberately left out
        user = f"CONTEXT:\n{_dump(context)}\n{locker_info}"

        result, errors = call_with_retries(runner, CommunicationOutput, COMMUNICATION_AGENT_SYSTEM_PROMPT, user, retries)
        trajectory = [f"communication_agent: failed {e}, retrying" for e in errors]
        update: dict = {"tool_calls_log": ["AGENT: communication_agent invoked"], "next_agent": "orchestrator"}
        if result is None:
            result = CommunicationOutput(
                tone_label=expected_tone,
                communication_message=(f"Hello {NAME_TOKEN}, we are aware of an issue with your delivery "
                                       "and are working to resolve it. A team member will follow up shortly."))
            update["escalated"] = True
            trajectory.append("communication_agent: all retries exhausted, using generic message with escalation")
        if result.tone_label != expected_tone:
            trajectory.append(f"communication_agent: tone corrected to {expected_tone} by tier policy")
            result = result.model_copy(update={"tone_label": expected_tone})
        update["communication_output"] = result.model_dump()
        trajectory.append(f"communication_agent: tone={result.tone_label}")
        update["trajectory_log"] = trajectory
        return validate_update("communication_agent", update)

    return node


def make_critic_communication(runner: StructuredRunner, retries: int = 3) -> Node:
    def node(state: PipelineState) -> dict:
        view = project_into(state, "critic_communication")
        profile = view.get("customer_profile", {})
        context = {
            "customer_tier": profile.get("tier"),
            "preferred_channel": profile.get("preferred_channel"),
            "active_credit": profile.get("active_credit", 0),
            "resolution": view.get("resolution_output", {}).get("resolution"),
            "exception_type": view.get("consolidated_event", {}).get("status_code"),
            "package_type": view.get("consolidated_event", {}).get("package_type"),
        }
        user = (f"VALIDATION CONTEXT:\n{_dump(context)}\n\n"
                f"COMMUNICATION AGENT OUTPUT:\n{_dump(view.get('communication_output', {}))}")
        result, errors = call_with_retries(runner, CriticCommunicationOutput, CRITIC_COMMUNICATION_SYSTEM_PROMPT, user, retries)
        trajectory = [f"critic_communication: failed {e}, retrying" for e in errors]
        update: dict = {"tool_calls_log": ["AGENT: critic_communication invoked"], "next_agent": "orchestrator"}
        if result is None:
            result = CriticCommunicationOutput(
                decision="ESCALATE", rationale="Critic unavailable after retries; escalating for human review.")
            trajectory.append("critic_communication: critic unavailable, escalating")
        update["critic_communication_output"] = result.model_dump()
        if result.decision == "ESCALATE":
            update["escalated"] = True
            trajectory.append(f"critic_resolution: decision={result.decision} reason={result.rationale[:300]}")
        update["trajectory_log"] = trajectory
        return validate_update("critic_communication", update)

    return node