import asyncio
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


def test_stdio_tools_surface_only_validated_read_access():
    async def check():
        params = StdioServerParameters(command=sys.executable, args=["-m", "playbook.mcp_server"])
        async with asyncio.timeout(10), stdio_client(params) as streams:
            async with ClientSession(*streams) as session:
                await session.initialize()
                tools = (await session.list_tools()).tools
                assert {tool.name for tool in tools} == {"get_job_status", "get_job_attempts"}
                for tool in tools:
                    assert tool.annotations.readOnlyHint
                    assert not tool.annotations.destructiveHint
                    for invalid in (0, 1_000_000, "142"):
                        result = await session.call_tool(tool.name, {"job_id": invalid})
                        assert result.isError

                status = await session.call_tool("get_job_status", {"job_id": 142})
                attempts = await session.call_tool("get_job_attempts", {"job_id": 142})
                assert status.structuredContent["data"]["timeout_seconds"] == 600
                assert [attempt["number"] for attempt in attempts.structuredContent["data"]] == [1, 2, 3]

    asyncio.run(check())
