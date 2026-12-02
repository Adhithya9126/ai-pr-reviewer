from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health_and_rules_endpoints():
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    rules = client.get("/v1/rules")
    assert rules.status_code == 200
    assert rules.json()["count"] >= 9


def test_review_diff_endpoint():
    diff = "\n".join([
        "diff --git a/app/calc.py b/app/calc.py",
        "--- /dev/null",
        "+++ b/app/calc.py",
        "@@ -0,0 +1,3 @@",
        "+def run_expr(expr: str):",
        "+    return eval(expr)",
    ])
    resp = client.post("/v1/review/diff", json={"diff": diff, "use_llm": False, "generate_tests": True})
    assert resp.status_code == 200
    body = resp.json()
    assert body["summary"]["high"] == 1
    assert body["findings"][0]["rule_id"] == "SEC003"
    assert body["summary"]["suggested_tests_count"] == 1
