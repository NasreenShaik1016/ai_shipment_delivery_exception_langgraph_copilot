"""Pipeline state and per-agent access rules.

The customer's name is deliberately NOT part of this state. State is traced and
logged, so only the communication step fetches the name, at draft time.
"""
import operator
from dataclasses import dataclass
from typing import Annotated, Any, Optional, TypedDict

class PipelineState(TypedDict, total=False):
    # Input
    raw_rows: list[dict]
    shipment_id: str

    # Preprocessor output
    consolidated_event: dict
    customer_profile: dict          # redacted: never contains the name
    locker_availability: list[dict]
    playbook_context: list[dict]
    escalation_signals: dict
    noise_override: bool
    guardrail_triggered: bool
    injection_matches: list[str]

    # Resolution and its critic
    resolution_output: dict
    critic_resolution_output: dict
    resolution_revision_count: int
    critic_feedback: str

    # Communication and its critic
    communication_output: dict
    critic_communication_output: dict

    # Routing and result
    next_agent: str
    max_loops: int
    escalated: bool
    tool_calls_log: Annotated[list[str], operator.add]
    trajectory_log: Annotated[list[str], operator.add]
    start_time: Optional[float]
    latency_sec: Optional[float]
    final_actions: list[dict]


@dataclass(frozen=True)
class Access:
    reads: frozenset[str]
    writes: frozenset[str]


_LOGS = {"tool_calls_log", "trajectory_log"}


def _access(reads: set[str], writes: set[str]) -> Access:
    return Access(frozenset(reads), frozenset(writes | _LOGS))


ACCESS: dict[str, Access] = {
    "preprocessor": _access(
        reads={"raw_rows", "shipment_id"},
        writes={"consolidated_event", "customer_profile", "locker_availability",
                "playbook_context", "escalation_signals", "noise_override",
                "guardrail_triggered", "injection_matches", "resolution_revision_count",
                "critic_feedback", "escalated", "start_time", "next_agent"},
    ),
    "orchestrator": _access(
        reads={"consolidated_event", "escalation_signals", "noise_override",
               "guardrail_triggered", "resolution_output", "critic_resolution_output",
               "resolution_revision_count", "max_loops", "communication_output",
               "critic_communication_output"},
        writes={"next_agent", "resolution_output", "critic_resolution_output", "escalated"},
    ),
    "resolution_agent": _access(
        reads={"consolidated_event", "customer_profile", "locker_availability",
               "playbook_context", "escalation_signals", "critic_feedback"},
        writes={"resolution_output", "escalated", "next_agent"},
    ),
    "critic_resolution": _access(
        reads={"consolidated_event", "customer_profile", "locker_availability",
               "playbook_context", "escalation_signals", "resolution_output",
               "resolution_revision_count"},
        writes={"critic_resolution_output", "resolution_revision_count",
                "critic_feedback", "escalated", "next_agent"},
    ),
    "communication_agent": _access(
        reads={"consolidated_event", "customer_profile", "locker_availability",
               "resolution_output"},
        writes={"communication_output", "escalated", "next_agent"},
    ),
    "critic_communication": _access(
        reads={"consolidated_event", "customer_profile", "resolution_output",
               "communication_output"},
        writes={"critic_communication_output", "escalated", "next_agent"},
    ),
    "finalize": _access(
        reads={"shipment_id", "guardrail_triggered", "resolution_output",
               "communication_output", "escalated", "resolution_revision_count",
               "start_time"},
        writes={"final_actions", "latency_sec", "next_agent"},
    ),
}


def project_into(state: PipelineState, agent: str) -> dict[str, Any]:
    """Return only the fields this agent is allowed to read."""
    allowed = ACCESS[agent].reads
    return {key: state[key] for key in allowed if key in state}


def validate_update(agent: str, update: dict[str, Any]) -> dict[str, Any]:
    """Reject updates that touch fields this agent doesn't own. Returns the update."""
    forbidden = set(update) - ACCESS[agent].writes
    if forbidden:
        raise PermissionError(f"{agent} may not write: {sorted(forbidden)}")
    return update


def new_state(shipment_id: str, rows: list[dict], max_loops: int = 2) -> PipelineState:
    return PipelineState(
        raw_rows=rows,
        shipment_id=shipment_id,
        consolidated_event={},
        customer_profile={},
        locker_availability=[],
        playbook_context=[],
        escalation_signals={},
        noise_override=False,
        guardrail_triggered=False,
        injection_matches=[],
        resolution_output={},
        critic_resolution_output={},
        resolution_revision_count=0,
        critic_feedback="",
        communication_output={},
        critic_communication_output={},
        next_agent="preprocessor",
        max_loops=max_loops,
        escalated=False,
        tool_calls_log=[],
        trajectory_log=[],
        start_time=None,
        latency_sec=None,
        final_actions=[],
    )