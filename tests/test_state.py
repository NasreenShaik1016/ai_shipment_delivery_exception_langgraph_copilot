import pytest

from delivery_copilot.graph.state import (
    ACCESS, PipelineState, new_state, project_into, validate_update,
)


def test_every_access_rule_uses_real_state_fields():
    fields = set(PipelineState.__annotations__)
    for agent, access in ACCESS.items():
        assert access.reads <= fields, agent
        assert access.writes <= fields, agent


def test_no_customer_name_anywhere_in_state():
    assert not any("name" in f or "pii" in f or "full" in f for f in PipelineState.__annotations__)


def test_projection_returns_only_allowed_fields():
    state = new_state("SHP-1", [{"x": 1}])
    view = project_into(state, "critic_communication")
    assert "playbook_context" not in view and "raw_rows" not in view
    assert "communication_output" in view


def test_agent_cannot_write_other_agents_fields():
    with pytest.raises(PermissionError):
        validate_update("communication_agent", {"resolution_output": {"resolution": "REPLACE"}})
    with pytest.raises(PermissionError):
        validate_update("critic_communication", {"resolution_output": {}})


def test_agent_can_write_its_own_fields_and_logs():
    update = {"resolution_output": {"is_exception": "YES"}, "trajectory_log": ["x"]}
    assert validate_update("resolution_agent", update) == update


def test_new_state_has_safe_defaults():
    state = new_state("SHP-1", [])
    assert state["escalated"] is False and state["max_loops"] == 2
    assert state["resolution_output"] == {}