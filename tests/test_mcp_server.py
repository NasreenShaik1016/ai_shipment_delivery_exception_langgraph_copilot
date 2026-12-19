import asyncio

import pytest

pytest.importorskip("mcp")

from delivery_copilot.config import Settings
from delivery_copilot.mcp_server.server import build_server


def test_expected_tools_are_registered(tmp_path):
    settings = Settings(customers_db_path=tmp_path / "unused.db")
    tools = asyncio.run(build_server(settings).list_tools())
    assert {t.name for t in tools} == {
        "lookup_customer_profile",
        "get_customer_name",
        "check_locker_availability",
        "check_escalation_rules",
    }