# Attaching VERIDICT MCP Server to Claude Desktop

The VERIDICT MCP server runs over local stdio, defaults to the least-privilege
`viewer` role, and exposes only read-only tools (`list_open_investigations`,
`get_investigation_by_id`, `verify_audit_chain`, `search_evidence`,
`get_decision_summary`). It never exposes approval, policy, audit-write,
shell, SQL, filesystem, or trading tools.

## Prerequisites

1. Repository checked out and dependencies installed (`uv sync`).
2. For live data: `docker compose up -d db` and `uv run python -m packages.db.migrate`.
3. Without `DATABASE_URL`, the server runs against the in-memory store (empty until events are submitted via the API).

## claude_desktop_config.json

Merge this block into your Claude Desktop config
(macOS: `~/Library/Application Support/Claude/claude_desktop_config.json`,
Windows: `%APPDATA%\Claude\claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "veridict-viewer": {
      "command": "uv",
      "args": ["run", "python", "-m", "services.mcp.server"],
      "cwd": "C:\\Users\\Vineet Kumar\\veridict",
      "env": {
        "VERIDICT_ENV": "development",
        "VERIDICT_MCP_ACTOR_ID": "claude-desktop-viewer",
        "VERIDICT_MCP_ROLE": "viewer",
        "VERIDICT_MCP_TENANT_ID": "default",
        "DATABASE_URL": "postgresql://veridict_runtime:REPLACE_WITH_RUNTIME_PASSWORD@127.0.0.1:5432/veridict"
      }
    }
  }
}
```

Adjust `cwd` to your checkout path and `DATABASE_URL` to your runtime role.
`VERIDICT_MCP_ROLE` may be `viewer` (default), `analyst`, `approver`, or `admin`;
keep `viewer` unless you need write tools (`submit_event`,
`replay_historical_decision`).

## Verify

1. Restart Claude Desktop.
2. Open the MCP/tools panel — `veridict-viewer` should connect and list the
   viewer-scoped tools.
3. Call `verify_audit_chain` — expect `{"valid": true, ...}`.

## Local inspector (no host required)

```powershell
npm install -g @modelcontextprotocol/inspector
mcp-inspector uv run python -m services.mcp.server
```
