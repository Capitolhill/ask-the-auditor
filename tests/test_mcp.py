"""Start the MCP server as a subprocess over stdio, as Claude Desktop would, and list its tools.
Calling search needs the built index and Ollama, so this test only checks the published tools."""

import asyncio

from mcp import Client, StdioServerParameters


def test_server_publishes_three_tools():
    async def list_tool_names():
        params = StdioServerParameters(command="uv", args=["run", "python", "-m", "ask_the_auditor.mcp_server"])
        async with Client(params) as client:
            return sorted(t.name for t in (await client.list_tools()).tools)

    assert asyncio.run(list_tool_names()) == ["get_report_metadata", "run_eval_summary", "search_reports"]
