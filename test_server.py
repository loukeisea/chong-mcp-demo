import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import server
from server import check_liquidity, get_fund_commitment, get_fund_terms, list_funds


def test_list_funds():
    funds = list_funds()
    assert len(funds) == 3
    assert [f["fund_id"] for f in funds] == ["PE-IV", "GROWTH-V", "DEFENSE-II"]
    assert funds[0]["unfunded_commitment"] == 4_000_000


def test_demo_scenario_pe_iv():
    commitment = get_fund_commitment("PE-IV", 2_000_000)
    assert commitment["status"] == "PASS"
    assert commitment["remaining_after_call"] == 2_000_000

    terms = get_fund_terms("Demo PE Fund IV", "2026-12-01", "2026-12-17")
    assert terms["status"] == "PASS"
    assert terms["actual_business_days"] == 12
    assert terms["required_notice_days"] == 10
    assert "LPA Section 4.2(a)" in terms["clause_ref"]

    liquidity = check_liquidity(2_000_000, "2026-12-17")
    assert liquidity["status"] == "FAIL"
    assert liquidity["gross_cash"] == 2_200_000
    assert liquidity["obligations_total"] == 700_000
    assert liquidity["net_available_cash"] == 1_500_000
    assert liquidity["funding_shortfall"] == 500_000
    assert liquidity["human_review_required"] is True
    assert liquidity["payment_executed"] is False


def test_empty_fund_identifier():
    for bad in ["", "   "]:
        with pytest.raises(ValueError, match="empty"):
            get_fund_commitment(bad, 100_000)


def test_ambiguous_fund_name():
    for ambiguous in ["Demo", "Fund"]:
        with pytest.raises(ValueError, match="Ambiguous"):
            get_fund_commitment(ambiguous, 100_000)


def test_unknown_fund_id():
    with pytest.raises(ValueError, match="Unknown fund"):
        get_fund_terms("NON-EXISTENT", "2026-12-01", "2026-12-17")


@pytest.mark.parametrize("bad_amount", [0, -1, -500_000, float("nan"), float("inf"), float("-inf")])
def test_invalid_and_non_finite_amounts(bad_amount):
    with pytest.raises(ValueError, match="finite number > 0"):
        get_fund_commitment("PE-IV", bad_amount)
    with pytest.raises(ValueError, match="finite number > 0"):
        check_liquidity(bad_amount, "2026-12-17")


def test_due_date_earlier_than_notice_date():
    with pytest.raises(ValueError, match="earlier"):
        get_fund_terms("PE-IV", "2026-12-17", "2026-12-01")


def test_exact_boundary_cases():
    # Capital call exactly equals remaining unfunded commitment ($4M)
    c = get_fund_commitment("PE-IV", 4_000_000)
    assert c["status"] == "PASS"
    assert c["remaining_after_call"] == 0

    # Capital call exceeds unfunded by $1 on GROWTH-V ($800K unfunded)
    assert get_fund_commitment("GROWTH-V", 800_001)["status"] == "FAIL"

    # Available liquidity ($1.5M) exactly equals call amount
    liq = check_liquidity(1_500_000, "2026-12-17")
    assert liq["status"] == "PASS"
    assert liq["funding_shortfall"] == 0

    # Short notice period fails on GROWTH-V (requires 15 business days)
    assert get_fund_terms("GROWTH-V", "2026-12-01", "2026-12-10")["status"] == "FAIL"


def test_live_csv_update_reflected_immediately(tmp_path, monkeypatch):
    shutil.copytree(server.DATA_DIR, tmp_path / "data")
    monkeypatch.setattr(server, "DATA_DIR", tmp_path / "data")

    before = check_liquidity(2_000_000, "2026-12-17")
    assert before["status"] == "FAIL"
    assert before["funding_shortfall"] == 500_000

    cash_file = tmp_path / "data" / "cash.csv"
    cash_file.write_text(
        cash_file.read_text(encoding="utf-8").replace(",2200000", ",3000000"),
        encoding="utf-8",
    )

    after = check_liquidity(2_000_000, "2026-12-17")
    assert after["status"] == "PASS"
    assert after["funding_shortfall"] == 0
    assert after["net_available_cash"] == 2_300_000


def test_mcp_stdio_end_to_end():
    """Spawn the real MCP server over stdio and verify initialize, tools/list, and tools/call."""
    server_path = Path(__file__).resolve().parent / "server.py"
    proc = subprocess.Popen(
        [sys.executable, str(server_path)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        def rpc(payload: dict) -> dict:
            assert proc.stdin is not None and proc.stdout is not None
            proc.stdin.write(json.dumps(payload) + "\n")
            proc.stdin.flush()
            line = proc.stdout.readline()
            assert line, "No response received from MCP server over stdio"
            return json.loads(line)

        init_resp = rpc({
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-11-25",
                "capabilities": {},
                "clientInfo": {"name": "pytest-mcp-client", "version": "1.0"},
            },
        })
        assert init_resp["result"]["serverInfo"]["name"] == "Capital Call Review Demo"
        assert "protocolVersion" in init_resp["result"]

        assert proc.stdin is not None
        proc.stdin.write(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n")
        proc.stdin.flush()

        tools_resp = rpc({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
        tool_names = [t["name"] for t in tools_resp["result"]["tools"]]
        assert tool_names == [
            "list_funds",
            "get_fund_commitment",
            "get_fund_terms",
            "check_liquidity",
        ]

        call_resp = rpc({
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {
                "name": "check_liquidity",
                "arguments": {"call_amount": 2_000_000, "due_date": "2026-12-17"},
            },
        })
        assert call_resp["result"]["isError"] is False
        body = json.loads(call_resp["result"]["content"][0]["text"])
        assert body["status"] == "FAIL"
        assert body["funding_shortfall"] == 500_000
        assert body["human_review_required"] is True
        assert body["payment_executed"] is False
    finally:
        proc.terminate()
        proc.wait(timeout=5)
