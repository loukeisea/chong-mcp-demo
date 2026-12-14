import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import server
from server import check_liquidity, get_cash_positions, list_scheduled_obligations


def test_get_cash_positions():
    res = get_cash_positions()
    assert res["region"] == "Canada"
    assert res["currency"] == "CAD"
    assert len(res["positions"]) == 3
    assert [p["account_id"] for p in res["positions"]] == [
        "ACCT_CAD_01",
        "MMF_CAD_01",
        "REV_CAD_01",
    ]
    assert all(p["currency"] == "CAD" for p in res["positions"])
    assert res["summary"]["immediate_operating_cash"] == 2_200_000
    assert res["summary"]["reserve_money_market"] == 3_000_000
    assert res["summary"]["available_credit_line"] == 5_000_000
    assert res["summary"]["total_accessible_liquidity"] == 10_200_000
    assert res["human_review_required"] is True
    assert res["payment_executed"] is False


def test_list_scheduled_obligations_all_and_filtered():
    all_obs = list_scheduled_obligations()
    assert all_obs["region"] == "Canada"
    assert all_obs["currency"] == "CAD"
    assert all_obs["through_date"] is None
    assert all_obs["count"] == 3
    assert all_obs["obligations_total"] == 1_000_000

    by_dec_17 = list_scheduled_obligations("2026-12-17")
    assert by_dec_17["through_date"] == "2026-12-17"
    assert by_dec_17["count"] == 2
    assert [o["item_id"] for o in by_dec_17["obligations"]] == ["OBL_2026_001", "OBL_2026_002"]
    assert all(o["currency"] == "CAD" for o in by_dec_17["obligations"])
    assert by_dec_17["obligations_total"] == 700_000

    early = list_scheduled_obligations("2026-12-10")
    assert early["count"] == 0
    assert early["obligations_total"] == 0


def test_demo_scenario_liquidity_shortfall():
    liq = check_liquidity(2_000_000, "2026-12-17")
    assert liq["status"] == "FAIL"
    assert liq["region"] == "Canada"
    assert liq["currency"] == "CAD"
    assert liq["gross_operating_cash"] == 2_200_000
    assert liq["obligations_total"] == 700_000
    assert liq["net_available_cash"] == 1_500_000
    assert liq["call_amount"] == 2_000_000
    assert liq["funding_shortfall"] == 500_000
    assert liq["human_review_required"] is True
    assert liq["payment_executed"] is False


def test_boundary_cases():
    # Exact net available cash (CAD $1.5M) -> PASS
    exact = check_liquidity(1_500_000, "2026-12-17")
    assert exact["status"] == "PASS"
    assert exact["funding_shortfall"] == 0

    # CAD $1 over net available -> FAIL with CAD $1 shortfall
    over = check_liquidity(1_500_001, "2026-12-17")
    assert over["status"] == "FAIL"
    assert over["funding_shortfall"] == 1

    # Before any obligations (Dec 10) -> full CAD $2.2M operating cash available -> PASS
    early = check_liquidity(2_000_000, "2026-12-10")
    assert early["status"] == "PASS"
    assert early["net_available_cash"] == 2_200_000

    # After Dec 29 obligation -> CAD $1.0M obligations -> CAD $1.2M net -> CAD $800K shortfall
    late = check_liquidity(2_000_000, "2026-12-30")
    assert late["status"] == "FAIL"
    assert late["obligations_total"] == 1_000_000
    assert late["net_available_cash"] == 1_200_000
    assert late["funding_shortfall"] == 800_000


@pytest.mark.parametrize("bad_amount", [0, -1, -500_000, float("nan"), float("inf"), float("-inf")])
def test_invalid_amounts(bad_amount):
    with pytest.raises(ValueError, match="finite number > 0"):
        check_liquidity(bad_amount, "2026-12-17")


@pytest.mark.parametrize("bad_date", ["", "   ", "12/17/2026", "not-a-date"])
def test_invalid_dates(bad_date):
    with pytest.raises(ValueError):
        check_liquidity(1_000_000, bad_date)
    with pytest.raises(ValueError):
        list_scheduled_obligations(bad_date)


def test_live_csv_update_reflected_immediately(tmp_path, monkeypatch):
    shutil.copytree(server.DATA_DIR, tmp_path / "data")
    monkeypatch.setattr(server, "DATA_DIR", tmp_path / "data")

    before = check_liquidity(2_000_000, "2026-12-17")
    assert before["status"] == "FAIL"
    assert before["funding_shortfall"] == 500_000

    positions_file = tmp_path / "data" / "positions.csv"
    positions_file.write_text(
        positions_file.read_text(encoding="utf-8").replace(",2200000,", ",3000000,"),
        encoding="utf-8",
    )

    after = check_liquidity(2_000_000, "2026-12-17")
    assert after["status"] == "PASS"
    assert after["funding_shortfall"] == 0
    assert after["net_available_cash"] == 2_300_000


def test_mcp_stdio_end_to_end():
    """Spawn the real Treasury MCP server over stdio and verify initialize, tools/list, and tools/call."""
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
        assert init_resp["result"]["serverInfo"]["name"] == "Treasury MCP Server"
        assert "protocolVersion" in init_resp["result"]

        assert proc.stdin is not None
        proc.stdin.write(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n")
        proc.stdin.flush()

        tools_resp = rpc({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
        tool_names = [t["name"] for t in tools_resp["result"]["tools"]]
        assert tool_names == [
            "get_cash_positions",
            "list_scheduled_obligations",
            "check_liquidity",
        ]

        pos_resp = rpc({
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "get_cash_positions", "arguments": {}},
        })
        assert pos_resp["result"]["isError"] is False
        pos_body = json.loads(pos_resp["result"]["content"][0]["text"])
        assert pos_body["currency"] == "CAD"
        assert pos_body["region"] == "Canada"
        assert pos_body["summary"]["reserve_money_market"] == 3_000_000

        obl_resp = rpc({
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {
                "name": "list_scheduled_obligations",
                "arguments": {"through_date": "2026-12-17"},
            },
        })
        assert obl_resp["result"]["isError"] is False
        obl_body = json.loads(obl_resp["result"]["content"][0]["text"])
        assert obl_body["currency"] == "CAD"
        assert obl_body["obligations_total"] == 700_000

        liq_resp = rpc({
            "jsonrpc": "2.0",
            "id": 5,
            "method": "tools/call",
            "params": {
                "name": "check_liquidity",
                "arguments": {"call_amount": 2_000_000, "due_date": "2026-12-17"},
            },
        })
        assert liq_resp["result"]["isError"] is False
        liq_body = json.loads(liq_resp["result"]["content"][0]["text"])
        assert liq_body["status"] == "FAIL"
        assert liq_body["currency"] == "CAD"
        assert liq_body["funding_shortfall"] == 500_000
        assert liq_body["human_review_required"] is True
        assert liq_body["payment_executed"] is False
    finally:
        proc.terminate()
        proc.wait(timeout=5)
