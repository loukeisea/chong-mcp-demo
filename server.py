"""Minimal Canadian Treasury MCP Server for Front Street Capital (CSV-backed, stdio)."""

from __future__ import annotations

import csv
import math
from datetime import date
from pathlib import Path

from mcp.server.mcpserver import MCPServer

DATA_DIR = Path(__file__).resolve().parent / "data"

mcp = MCPServer(
    name="Treasury MCP Server",
    instructions=(
        "Read-only Canadian Treasury MCP server for Front Street Capital (Canada). "
        "All balances, obligations, and liquidity checks are denominated in CAD. "
        "Use get_cash_positions, list_scheduled_obligations, and check_liquidity "
        "to verify CAD cash availability and funding options for capital calls. "
        "Never invent numbers, and always state that human review is required "
        "and no payment is executed."
    ),
)


# ---------------------------------------------------------------------------
# Helpers: read CSVs fresh on every call (so live edits take effect immediately)
# ---------------------------------------------------------------------------

def load_csv(filename: str) -> list[dict[str, str]]:
    with (DATA_DIR / filename).open("r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def validate_positive_amount(call_amount: float) -> None:
    if not math.isfinite(call_amount) or call_amount <= 0:
        raise ValueError("call_amount must be a finite number > 0.")


def parse_iso_date(value: str, field_name: str) -> date:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{field_name} cannot be empty. Expected YYYY-MM-DD.")
    try:
        return date.fromisoformat(cleaned)
    except ValueError as exc:
        raise ValueError(f"Invalid {field_name} '{value}'. Expected YYYY-MM-DD.") from exc


# ---------------------------------------------------------------------------
# MCP Tools (3 pure-Treasury, read-only tools — Canada / CAD)
# ---------------------------------------------------------------------------

@mcp.tool()
def get_cash_positions() -> dict:
    """Return current Canadian Treasury cash balances (CAD) across operating accounts, money market reserves, and credit lines."""
    rows = load_csv("positions.csv")
    positions = [
        {
            "account_id": r["account_id"],
            "account_name": r["account_name"],
            "account_type": r["account_type"],
            "currency": r["currency"],
            "balance": float(r["balance"]),
            "liquidity_tier": r["liquidity_tier"],
            "as_of_date": r["as_of_date"],
        }
        for r in rows
    ]

    operating = sum(p["balance"] for p in positions if p["account_type"] == "operating_cash")
    mmf = sum(p["balance"] for p in positions if p["account_type"] == "money_market")
    credit = sum(p["balance"] for p in positions if p["account_type"] == "credit_line")

    return {
        "region": "Canada",
        "currency": "CAD",
        "positions": positions,
        "summary": {
            "immediate_operating_cash": operating,
            "reserve_money_market": mmf,
            "available_credit_line": credit,
            "total_accessible_liquidity": operating + mmf + credit,
        },
        "human_review_required": True,
        "payment_executed": False,
    }


@mcp.tool()
def list_scheduled_obligations(through_date: str | None = None) -> dict:
    """List scheduled Canadian Treasury payment obligations (CAD), optionally filtered to items due on or before through_date (YYYY-MM-DD)."""
    cutoff = parse_iso_date(through_date, "through_date") if through_date is not None else None
    rows = load_csv("obligations.csv")

    obligations = []
    for r in rows:
        item_due = date.fromisoformat(r["due_date"])
        if cutoff is None or item_due <= cutoff:
            obligations.append({
                "item_id": r["item_id"],
                "description": r["description"],
                "currency": r["currency"],
                "due_date": r["due_date"],
                "amount": float(r["amount"]),
                "category": r["category"],
            })

    obligations.sort(key=lambda o: o["due_date"])
    total = sum(o["amount"] for o in obligations)

    return {
        "region": "Canada",
        "through_date": cutoff.isoformat() if cutoff is not None else None,
        "currency": "CAD",
        "count": len(obligations),
        "obligations_total": total,
        "obligations": obligations,
    }


@mcp.tool()
def check_liquidity(call_amount: float, due_date: str) -> dict:
    """Check net available CAD operating cash against scheduled Canadian Treasury obligations due on or before due_date (YYYY-MM-DD)."""
    validate_positive_amount(call_amount)
    target_due = parse_iso_date(due_date, "due_date")

    positions = load_csv("positions.csv")
    gross_operating_cash = sum(
        float(r["balance"]) for r in positions if r["account_type"] == "operating_cash"
    )

    obligations_result = list_scheduled_obligations(target_due.isoformat())
    obligations_due = obligations_result["obligations"]
    obligations_total = obligations_result["obligations_total"]

    net_available = gross_operating_cash - obligations_total
    shortfall = max(0.0, call_amount - net_available)

    return {
        "status": "PASS" if shortfall == 0 else "FAIL",
        "region": "Canada",
        "currency": "CAD",
        "due_date": target_due.isoformat(),
        "gross_operating_cash": gross_operating_cash,
        "obligations_due": obligations_due,
        "obligations_total": obligations_total,
        "net_available_cash": net_available,
        "call_amount": call_amount,
        "funding_shortfall": shortfall,
        "human_review_required": True,
        "payment_executed": False,
    }


if __name__ == "__main__":
    mcp.run(transport="stdio")
