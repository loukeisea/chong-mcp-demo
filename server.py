"""Minimal Capital Call Review MCP Server (CSV-backed, stdio)."""

from __future__ import annotations

import csv
import math
from datetime import date, timedelta
from pathlib import Path

from mcp.server.mcpserver import MCPServer

DATA_DIR = Path(__file__).resolve().parent / "data"

mcp = MCPServer(
    name="Capital Call Review Demo",
    instructions=(
        "Read-only MCP server for LP Capital Call review. "
        "Always call get_fund_commitment, get_fund_terms, and check_liquidity "
        "to verify a capital call notice. Never invent numbers, and always state "
        "that human review is required and no payment is executed."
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


def find_fund(fund_id: str) -> dict[str, str]:
    needle = fund_id.strip().lower()
    if not needle:
        raise ValueError("fund_id cannot be empty.")

    funds = load_csv("funds.csv")

    # 1. Exact match on fund_id
    for row in funds:
        if needle == row["fund_id"].lower():
            return row

    # 2. Exact match on fund_name
    for row in funds:
        if needle == row["fund_name"].lower():
            return row

    # 3. Unique substring match on fund_name (never silently pick the first of multiple)
    matches = [row for row in funds if needle in row["fund_name"].lower()]
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        matched = ", ".join(f"{r['fund_id']} ({r['fund_name']})" for r in matches)
        raise ValueError(
            f"Ambiguous fund '{fund_id}'. Matches multiple funds: {matched}. Please specify exact fund_id."
        )

    available = ", ".join(f"{r['fund_id']} ({r['fund_name']})" for r in funds)
    raise ValueError(f"Unknown fund '{fund_id}'. Available: {available}")


def count_business_days(start: date, end: date) -> int:
    """Count Mon-Fri weekdays strictly after start up to and including end (no holiday calendar in prototype)."""
    if end < start:
        raise ValueError("due_date cannot be earlier than notice_date.")
    days, cursor = 0, start
    while cursor < end:
        cursor += timedelta(days=1)
        if cursor.weekday() < 5:  # Mon-Fri
            days += 1
    return days


# ---------------------------------------------------------------------------
# MCP Tools
# ---------------------------------------------------------------------------

@mcp.tool()
def list_funds() -> list[dict]:
    """List all funds from data/funds.csv with unfunded commitment."""
    result = []
    for row in load_csv("funds.csv"):
        total = float(row["total_commitment"])
        funded = float(row["funded_amount"])
        result.append({
            "fund_id": row["fund_id"],
            "fund_name": row["fund_name"],
            "total_commitment": total,
            "funded_amount": funded,
            "unfunded_commitment": total - funded,
            "required_notice_days": int(row["required_notice_days"]),
            "clause_ref": row["clause_ref"],
        })
    return result


@mcp.tool()
def get_fund_commitment(fund_id: str, call_amount: float) -> dict:
    """Check whether unfunded commitment covers the requested capital call."""
    validate_positive_amount(call_amount)

    fund = find_fund(fund_id)
    total = float(fund["total_commitment"])
    funded = float(fund["funded_amount"])
    unfunded = total - funded
    passed = call_amount <= unfunded

    return {
        "status": "PASS" if passed else "FAIL",
        "fund_id": fund["fund_id"],
        "fund_name": fund["fund_name"],
        "total_commitment": total,
        "funded_amount": funded,
        "unfunded_commitment": unfunded,
        "call_amount": call_amount,
        "remaining_after_call": unfunded - call_amount,
    }


@mcp.tool()
def get_fund_terms(fund_id: str, notice_date: str, due_date: str) -> dict:
    """Check whether business days between notice_date and due_date satisfy LPA terms."""
    fund = find_fund(fund_id)
    actual_days = count_business_days(
        date.fromisoformat(notice_date),
        date.fromisoformat(due_date),
    )
    required_days = int(fund["required_notice_days"])
    passed = actual_days >= required_days

    return {
        "status": "PASS" if passed else "FAIL",
        "fund_id": fund["fund_id"],
        "fund_name": fund["fund_name"],
        "notice_date": notice_date,
        "due_date": due_date,
        "actual_business_days": actual_days,
        "required_notice_days": required_days,
        "clause_ref": fund["clause_ref"],
        "clause_summary": fund["clause_summary"],
    }


@mcp.tool()
def check_liquidity(call_amount: float, due_date: str) -> dict:
    """Check net available cash against obligations due on or before due_date."""
    validate_positive_amount(call_amount)

    target_due = date.fromisoformat(due_date)
    rows = load_csv("cash.csv")

    gross_cash = sum(float(r["amount"]) for r in rows if r["type"] == "balance")
    obligations = [
        {
            "item_id": r["item_id"],
            "description": r["description"],
            "due_date": r["due_date"],
            "amount": float(r["amount"]),
        }
        for r in rows
        if r["type"] == "obligation" and date.fromisoformat(r["due_date"]) <= target_due
    ]
    obligations_total = sum(o["amount"] for o in obligations)
    net_available = gross_cash - obligations_total
    shortfall = max(0.0, call_amount - net_available)

    return {
        "status": "PASS" if shortfall == 0 else "FAIL",
        "due_date": due_date,
        "gross_cash": gross_cash,
        "obligations_due": obligations,
        "obligations_total": obligations_total,
        "net_available_cash": net_available,
        "call_amount": call_amount,
        "funding_shortfall": shortfall,
        "human_review_required": True,
        "payment_executed": False,
    }


if __name__ == "__main__":
    mcp.run(transport="stdio")
