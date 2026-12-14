# chong-mcp-demo — Treasury MCP Server (Front Street Capital, Canada)

Minimal local **Model Context Protocol (MCP)** server demo: 2 CSV files + 1 Python file implementing deterministic, read-only Canadian LP Treasury checks (in **CAD**) over `stdio`.

Designed to demonstrate connecting **one Treasury MCP Server** to **two different AI apps (e.g., Codex & GrokBuild)** with zero integration code rewritten.

## Project Structure

```
chong-mcp-demo/
├── data/
│   ├── positions.csv    # CAD Operating ($2.2M), CAD Money Market Fund ($3.0M), CAD Revolver Credit Line ($5.0M)
│   └── obligations.csv  # Scheduled CAD outflows (Canada Growth Fund II Fee $450K, Canadian Custodian/Audit $250K, CAD FX Collateral $300K)
├── server.py            # 3 pure-Treasury, read-only MCP tools (CAD) over stdio
├── test_server.py       # Unit, boundary & end-to-end MCP stdio integration tests
└── pyproject.toml       # Pinned to mcp==2.3.0
```

> CSVs are re-read on every tool invocation so live edits during a demo take effect immediately without restarting the server.

## Exposed MCP Tools (Read-Only, CAD)

1. `get_cash_positions()` — Return Canadian Treasury cash balances (CAD) across operating accounts, MMF reserves, and credit lines
2. `list_scheduled_obligations(through_date?)` — List scheduled CAD payables (optionally filtered to items due on or before `YYYY-MM-DD`)
3. `check_liquidity(call_amount, due_date)` — Check net available CAD operating cash against scheduled obligations due on or before `due_date`, reporting any shortfall (`human_review_required: true`, `payment_executed: false`)

## Quick Start

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/python -m pytest -v
```

## Connect to Codex / GrokBuild / Claude Desktop (`stdio`)

```json
{
  "mcpServers": {
    "treasury-mcp": {
      "command": "/Users/<yourname>/demo/chong-mcp-demo/.venv/bin/python",
      "args": ["/Users/<yourname>/demo/chong-mcp-demo/server.py"]
    }
  }
}
```

## Live Demo Prompt (Run Identically in Codex, Then GrokBuild)

> *"Accounting and Legal already cleared our CAD $2,000,000 capital call due 2026-12-17. Check Treasury liquidity, show what obligations are scheduled before that date, and tell me where we can source any shortfall."*

Expected deterministic result:
- **`check_liquidity(2000000, "2026-12-17")` → `FAIL`**:
  - CAD operating cash: `CAD $2,200,000`
  - Scheduled CAD obligations due by Dec 17 (`list_scheduled_obligations`): `CAD $450,000` (Canada Growth Fund II Q4 Fee, Dec 12) + `CAD $250,000` (Canadian Custodian & Audit Fee, Dec 15) = `CAD $700,000`
  - Net available CAD operating cash: `CAD $1,500,000` → **`CAD $500,000` funding shortfall**
- **`get_cash_positions()`**: Shows `CAD $3,000,000` in **CAD Money Market Fund** and `CAD $5,000,000` **CAD Revolver Credit Line** available to cover the `CAD $500K` gap.
- Explicitly confirms **`human_review_required: true`** and **`payment_executed: false`**.
