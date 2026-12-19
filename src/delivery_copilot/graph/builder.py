from ..agents.nodes import (
    NAME_TOKEN, make_communication_agent, make_critic_communication,
    make_critic_resolution, make_resolution_agent, render_message,
)
from ..agents.runner import StructuredRunner
from ..tools.gateway import ToolGateway
from .nodes import finalize_node, make_preprocessor, orchestrator_node
from .state import PipelineState, new_state

WORKERS = ["resolution_agent", "critic_resolution", "communication_agent", "critic_communication"]
ROUTES = [*WORKERS, "finalize"]
LOG_KEYS = ("tool_calls_log", "trajectory_log")


def build_nodes(tools: ToolGateway, gen_runner: StructuredRunner,
                critic_runner: StructuredRunner | None = None, retries: int = 3) -> dict:
    critic_runner = critic_runner or gen_runner
    return {
        "preprocessor": make_preprocessor(tools),
        "orchestrator": orchestrator_node,
        "resolution_agent": make_resolution_agent(gen_runner, retries),
        "critic_resolution": make_critic_resolution(critic_runner, retries),
        "communication_agent": make_communication_agent(gen_runner, retries),
        "critic_communication": make_critic_communication(critic_runner, retries),
        "finalize": finalize_node,
    }


def apply_update(state: dict, update: dict) -> None:
    """Merge a node's update. Log fields append; everything else overwrites."""
    for key, value in update.items():
        state[key] = [*state.get(key, []), *value] if key in LOG_KEYS else value


def run_local(nodes: dict, state: PipelineState, max_steps: int = 60) -> dict:
    """Same routing as the LangGraph graph, with no LangGraph needed."""
    state = dict(state)
    node = "preprocessor"
    for _ in range(max_steps):
        apply_update(state, nodes[node](state))
        if node == "finalize":
            return state
        node = state["next_agent"] if node == "orchestrator" else "orchestrator"
        if node != "orchestrator" and node not in ROUTES:
            raise RuntimeError(f"Unknown route: {node!r}")
    raise RuntimeError("Pipeline did not finish within the step limit")


def build_langgraph(nodes: dict):
    from langgraph.graph import END, StateGraph

    graph = StateGraph(PipelineState)
    for name, fn in nodes.items():
        graph.add_node(name, fn)
    graph.set_entry_point("preprocessor")
    graph.add_edge("preprocessor", "orchestrator")
    graph.add_conditional_edges("orchestrator", lambda s: s["next_agent"], {r: r for r in ROUTES})
    for worker in WORKERS:
        graph.add_edge(worker, "orchestrator")
    graph.add_edge("finalize", END)
    return graph.compile()


def process_shipment(invoke, tools: ToolGateway, shipment_id: str, rows: list,
                     max_loops: int = 2) -> dict:
    """Run the pipeline, then fill in the customer's first name AFTER the graph finishes."""
    plain = [r.model_dump() if hasattr(r, "model_dump") else dict(r) for r in rows]
    state = invoke(new_state(shipment_id, plain, max_loops))
    final = dict(state["final_actions"][0])
    if NAME_TOKEN in final.get("message", ""):
        customer_id = (state.get("consolidated_event") or {}).get("customer_id")
        name = tools.get_customer_name(customer_id) if customer_id else None
        final["message"] = render_message(final["message"], name)
    return {"final": final, "state": state}