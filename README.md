# chong-mcp-demo — Capital Call Review MCP Server

Minimal local **Model Context Protocol (MCP)** server demo: 2 CSV files + 1 Python file implementing deterministic, read-only institutional LP Capital Call checks over `stdio`.

## Project Structure

```
chong-mcp-demo/
├── data/
│   ├── funds.csv       # Fund commitments & LPA notice terms (PE-IV, GROWTH-V, DEFENSE-II)
│   └── cash.csv        # Treasury operating cash & scheduled obligations (ACCT-USD-01, OBL-2026-001..003)
├── server.py           # 4 curated, read-only MCP tools over stdio
├── test_server.py      # Unit, boundary & end-to-end MCP stdio integration tests
└── pyproject.toml      # Pinned to mcp==2.3.0
```

> CSVs are re-read on every tool invocation so live edits during a demo take effect immediately without restarting the server.

## Exposed MCP Tools (Read-Only)

1. `list_funds()` — List all funds in `data/funds.csv` with unfunded commitments
2. `get_fund_commitment(fund_id, call_amount)` — Check whether unfunded commitment covers the call
3. `get_fund_terms(fund_id, notice_date, due_date)` — Check Mon–Fri business days against LPA notice period
4. `check_liquidity(call_amount, due_date)` — Check net available cash against obligations due on or before `due_date`

## Quick Start

### macOS / Linux
```bash
git clone https://github.com/loukeisea/chong-mcp-demo.git
cd chong-mcp-demo
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/python -m pytest -v
```

### Windows (PowerShell)
```powershell
git clone https://github.com/loukeisea/chong-mcp-demo.git
cd chong-mcp-demo
python -m venv .venv
.venv\Scripts\pip install -e ".[dev]"
.venv\Scripts\python -m pytest -v
```

## Connect to Claude Desktop / Cursor (`stdio`)

**macOS:**
```json
{
  "mcpServers": {
    "capital-call-review": {
      "command": "/Users/<yourname>/demo/chong-mcp-demo/.venv/bin/python",
      "args": ["/Users/<yourname>/demo/chong-mcp-demo/server.py"]
    }
  }
}
```

**Windows:**
```json
{
  "mcpServers": {
    "capital-call-review": {
      "command": "C:\\demo\\chong-mcp-demo\\.venv\\Scripts\\python.exe",
      "args": ["C:\\demo\\chong-mcp-demo\\server.py"]
    }
  }
}
```

## Demo Prompt

> *"Review this $2,000,000 capital call for Demo PE Fund IV (notice date 2026-12-01, due date 2026-12-17). Check commitment, contract terms, and liquidity, and give a recommendation."*

Expected deterministic result:
- **Commitment (`PASS`)**: `$10M` total, `$6M` funded, `$4M` unfunded (`$2M` remaining)
- **Terms (`PASS`)**: `12` business days ≥ `10` required (`LPA Section 4.2(a)`)
- **Liquidity (`FAIL`)**: `$2.2M` gross − `$700K` obligations due by Dec 17 = `$1.5M` net → **`$500,000` shortfall**
