import pytest

from delivery_copilot.agents.nodes import (
    make_communication_agent, make_critic_communication, make_critic_resolution,
    make_resolution_agent, render_message,
)
from delivery_copilot.agents.schemas import (
    CommunicationOutput, CriticCommunicationOutput, CriticResolutionOutput, ResolutionOutput,
)
from delivery_copilot.graph.state import new_state


class FakeRunner:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []

    def run(self, schema, system_prompt, user_content):
        self.calls.append((schema, system_prompt, user_content))
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def make_state(**overrides):
    state = new_state("SHP-1", [])
    state.update(
        consolidated_event={"shipment_id": "SHP-1", "status_code": "ATTEMPTED",
                            "status_description": "No answer", "package_type": "STANDARD",
                            "package_size": "MEDIUM", "attempt_number": 1},
        customer_profile={"tier": "VIP", "preferred_channel": "EMAIL", "active_credit": 15.0},
        locker_availability=[{"locker_id": "L1", "address": "9 Pine St",
                              "operating_hours": "6am-10pm", "eligible": True}],
        playbook_context=[{"page": 4, "content": "Damaged packages must be replaced."}],
        escalation_signals={"has_triggers": False, "triggers": []},
    )
    state.update(overrides)
    return state


GOOD = ResolutionOutput(is_exception="YES", resolution="RESCHEDULE", rationale="First attempt")


def test_resolution_happy_path():
    out = make_resolution_agent(FakeRunner(GOOD))(make_state())
    assert out["resolution_output"]["resolution"] == "RESCHEDULE"
    assert "AGENT: resolution_agent invoked" in out["tool_calls_log"]
    assert "escalated" not in out


def test_resolution_retries_then_succeeds():
    runner = FakeRunner(RuntimeError("boom"), GOOD)
    out = make_resolution_agent(runner)(make_state())
    assert len(runner.calls) == 2
    assert any("failed attempt 1" in line for line in out["trajectory_log"])
    assert "escalated" not in out


def test_resolution_falls_back_and_escalates():
    out = make_resolution_agent(FakeRunner(*[RuntimeError("x")] * 3))(make_state())
    assert out["resolution_output"]["resolution"] == "RESCHEDULE"
    assert out["escalated"] is True


def test_critic_feedback_reaches_the_prompt():
    runner = FakeRunner(GOOD)
    make_resolution_agent(runner)(make_state(critic_feedback="Locker is full"))
    assert "Locker is full" in runner.calls[0][1]


def test_resolution_schema_rejects_inconsistent_pairs():
    with pytest.raises(ValueError):
        ResolutionOutput(is_exception="YES", resolution="N/A", rationale="x")
    with pytest.raises(ValueError):
        ResolutionOutput(is_exception="NO", resolution="RESCHEDULE", rationale="x")


def test_critic_revise_increments_count_and_stores_feedback():
    runner = FakeRunner(CriticResolutionOutput(decision="REVISE", rationale="Use a locker"))
    out = make_critic_resolution(runner)(make_state(
        resolution_output=GOOD.model_dump(), resolution_revision_count=1))
    assert out["resolution_revision_count"] == 2
    assert out["critic_feedback"] == "Use a locker"
    assert "escalated" not in out


def test_critic_escalate_sets_flag():
    runner = FakeRunner(CriticResolutionOutput(decision="ESCALATE", rationale="Risky"))
    out = make_critic_resolution(runner)(make_state(resolution_output=GOOD.model_dump()))
    assert out["escalated"] is True


def test_critic_failure_escalates_instead_of_crashing():
    out = make_critic_resolution(FakeRunner(*[RuntimeError("x")] * 3))(
        make_state(resolution_output=GOOD.model_dump()))
    assert out["critic_resolution_output"]["decision"] == "ESCALATE"
    assert out["escalated"] is True


def test_tone_is_set_by_tier_not_by_the_llm():
    wrong = CommunicationOutput(tone_label="CASUAL", communication_message="Hi {customer_name}")
    out = make_communication_agent(FakeRunner(wrong))(make_state(resolution_output=GOOD.model_dump()))
    assert out["communication_output"]["tone_label"] == "FORMAL"  # VIP


def test_locker_details_only_sent_for_reroute():
    reply = CommunicationOutput(tone_label="FORMAL", communication_message="Hello {customer_name}")
    reroute = FakeRunner(reply)
    make_communication_agent(reroute)(make_state(
        resolution_output={"is_exception": "YES", "resolution": "REROUTE_TO_LOCKER", "rationale": "r"}))
    assert "9 Pine St" in reroute.calls[0][2]

    reschedule = FakeRunner(reply)
    make_communication_agent(reschedule)(make_state(resolution_output=GOOD.model_dump()))
    assert "9 Pine St" not in reschedule.calls[0][2]


def test_communication_fallback_uses_placeholder_and_escalates():
    out = make_communication_agent(FakeRunner(*[RuntimeError("x")] * 3))(
        make_state(resolution_output=GOOD.model_dump()))
    assert "{customer_name}" in out["communication_output"]["communication_message"]
    assert out["escalated"] is True


def test_render_message_fills_first_name():
    assert render_message("Hello {customer_name},", "John Smith") == "Hello John,"
    assert render_message("Hello {customer_name},", None) == "Hello there,"


def test_communication_critic_failure_escalates():
    out = make_critic_communication(FakeRunner(*[RuntimeError("x")] * 3))(make_state(
        resolution_output=GOOD.model_dump(),
        communication_output={"tone_label": "FORMAL", "communication_message": "Hello {customer_name}"}))
    assert out["critic_communication_output"]["decision"] == "ESCALATE"
    assert out["escalated"] is True