from app.reviewer import review_diff_sync


def test_review_diff_sync_produces_findings_tests_and_markdown():
    diff = "\n".join([
        "diff --git a/auth/token.py b/auth/token.py",
        "--- /dev/null",
        "+++ b/auth/token.py",
        "@@ -0,0 +1,5 @@",
        "+def verify_token(token: str):",
        "+    secret_key = 'prod-hardcoded-super-secret-value'",
        "+    if token == None:",
        "+        raise ValueError('missing token')",
        "+    return token == secret_key",
    ])
    res = review_diff_sync(diff)
    assert res.summary.files_analyzed == 1
    assert res.summary.total_findings == 2
    assert {f.rule_id for f in res.findings} == {"SEC001", "BUG004"}
    assert res.summary.suggested_tests_count == 1
    assert "<!-- ai-pr-reviewer-report -->" in res.markdown_report
    assert "test_verify_token_happy_path" in res.markdown_report
