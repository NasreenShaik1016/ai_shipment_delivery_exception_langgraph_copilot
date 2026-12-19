import asyncio
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

SRC = Path(__file__).resolve().parents[1] / "src"


async def main() -> None:
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "delivery_copilot.mcp_server"],
        env={"PYTHONPATH": str(SRC)},
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            tools = await session.list_tools()
            print("Tools:", [t.name for t in tools.tools])

            result = await session.call_tool(
                "check_escalation_rules",
                {
                    "customer_tier": "VIP",
                    "exceptions_last_90d": 5,
                    "attempt_number": 3,
                    "package_type": "STANDARD",
                    "status_code": "ATTEMPTED",
                    "status_description": "No answer",
                },
            )
            print("Escalation:", result.content[0].text)


asyncio.run(main())