# Using Ask the Auditor from Claude Desktop (MCP)

The MCP server publishes three read-only tools: `search_reports`, `get_report_metadata`
and `run_eval_summary`. Claude Desktop starts the server itself and talks to it over
stdin/stdout. Nothing is sent anywhere except between Claude Desktop and your own machine
(the search uses the local Ollama server; Claude Desktop's model sees the passages returned).

## Connect it (about 2 minutes)

1. Make sure the index is built (`make index`) and Ollama is running (`ollama serve`).
2. Claude Desktop: Settings > Developer > Edit Config. This opens
   `~/Library/Application Support/Claude/claude_desktop_config.json`. Add:

```json
{
  "mcpServers": {
    "ask-the-auditor": {
      "command": "/opt/homebrew/bin/uv",
      "args": ["run", "--project", "/ABSOLUTE/PATH/TO/audit-agent",
               "python", "-m", "ask_the_auditor.mcp_server"]
    }
  }
}
```

3. Restart Claude Desktop. The tools appear under the tools (hammer/plug) icon.
4. Try: "Using ask-the-auditor, what did VAGO find about the planned surgery waiting list?
   Cite report and page." and "Show me the evaluation summary."

## Test without Claude Desktop

`uv run pytest tests/test_mcp.py` starts the server as a subprocess over stdio and calls all
three tools, exactly as a client would.
