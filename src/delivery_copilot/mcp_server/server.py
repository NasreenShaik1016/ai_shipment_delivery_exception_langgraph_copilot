"""MCP server exposing the copilot's read-only data tools.

Decisions (resolution, notification) stay in the agents. This server only
serves lookups and deterministic rule evaluation.
"""
import logging

from mcp.server.fastmcp import FastMCP

from ..config import Settings, get_settings
from ..data.repositories import CustomerRepository, LockerRepository
from ..tools.escalation import check_escalation_rules as _check_escalation_rules
from ..tools.lockers import check_locker_availability as _check_locker_availability

logger = logging.getLogger(__name__)


def build_server(settings: Settings | None = None) -> FastMCP:
    settings = settings or get_settings()
    customers = CustomerRepository(settings.customers_db_path)
    lockers = LockerRepository(settings.customers_db_path)

    mcp = FastMCP("delivery-exception-tools")

    @mcp.tool()
    def lookup_customer_profile(customer_id: str) -> dict:
        """Return a customer's redacted profile (tier, channel, exceptions, credit). Never includes the name."""
        logger.info("tool=lookup_customer_profile")  # never log customer data
        profile = customers.get(customer_id, include_name=False)
        return {"found": profile is not None, "profile": profile or {}}

    @mcp.tool()
    def get_customer_name(customer_id: str) -> dict:
        """Return the customer's name. Only for drafting customer communication."""
        logger.info("tool=get_customer_name")
        profile = customers.get(customer_id, include_name=True)
        return {"found": profile is not None, "name": (profile or {}).get("name")}

    @mcp.tool()
    def check_locker_availability(zip_code: str, package_size: str) -> dict:
        """List lockers in a ZIP code with eligibility and a reason for each."""
        logger.info("tool=check_locker_availability")
        found = lockers.by_zip(zip_code)
        return {"lockers": _check_locker_availability(found, package_size)}

    @mcp.tool()
    def check_escalation_rules(
        customer_tier: str,
        exceptions_last_90d: int,
        attempt_number: int,
        package_type: str,
        status_code: str,
        status_description: str,
    ) -> dict:
        """Evaluate the deterministic escalation rules. No LLM involved."""
        logger.info("tool=check_escalation_rules")
        return _check_escalation_rules(
            customer_tier, exceptions_last_90d, attempt_number,
            package_type, status_code, status_description,
        )

    return mcp


def main() -> None:
    from ..logging_config import configure_logging

    configure_logging(get_settings().log_level)
    build_server().run(transport="stdio")