import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import pytest
from fastapi.testclient import TestClient
from app.app import app

client = TestClient(app)

def test_analyze_integration():
    headers = {"Authorization": "Bearer " + os.environ.get("SUN_API_KEY", "")}
    resp = goi_analyze(client, "/analyze", json={"input": "Hay thống kê sản lượng 1 năm qua theo line", "context": {"mesToken": "token-test-b111-gia"}}, headers=headers)
    assert resp.status_code == 200, resp.text
    j = resp.json()

    # Basic shape
    assert "user_input" in j
    assert "intent" in j
    assert "planner_result" in j

    # Intent checks
    intent = j["intent"]
    assert isinstance(intent, dict)
    assert intent.get("intent") == "report"

    # Planner result checks
    pr = j["planner_result"]
    assert isinstance(pr, dict)
    assert "data" in pr and isinstance(pr["data"], list)
    assert pr.get("count") == len(pr["data"])

    # Decision (planner response) should be present and contain data as well
    decision = j.get("decision")
    assert isinstance(decision, dict)
    assert "data" in decision
