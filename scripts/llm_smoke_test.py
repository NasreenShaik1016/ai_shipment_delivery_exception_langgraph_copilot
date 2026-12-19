import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from delivery_copilot.agents.nodes import make_resolution_agent
from delivery_copilot.agents.runner import LangChainRunner
from delivery_copilot.config import get_settings
from delivery_copilot.graph.state import new_state

settings = get_settings()
if settings.openai_api_key is None:
    sys.exit("Set OPENAI_API_KEY in .env first")

runner = LangChainRunner(settings.gen_model, settings.openai_api_key.get_secret_value(),
                         settings.llm_timeout_sec, base_url=settings.openai_base_url)
state = new_state("SHP-DEMO", [])
state.update(
    consolidated_event={"status_code": "DAMAGED", "package_type": "PERISHABLE",
                        "status_description": "Box crushed, contents leaking", "attempt_number": 1},
    customer_profile={"tier": "VIP", "preferred_channel": "EMAIL", "exceptions_last_90d": 4},
    locker_availability=[],
    playbook_context=[{"page": 4, "content": "Severe damage: do not deliver; replace the package."}],
    escalation_signals={"has_triggers": True, "triggers": ["AUTOMATIC: Damaged perishable package"]},
)
print(make_resolution_agent(runner)(state))