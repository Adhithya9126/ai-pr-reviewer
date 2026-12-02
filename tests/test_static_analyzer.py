from app.diff_parser import parse_unified_diff
from app.static_analyzer import analyze_file_diff


def test_detects_sql_injection_and_ignores_parameterized_query():
    bad_diff = "\n".join([
        "diff --git a/db.py b/db.py",
        "--- /dev/null",
        "+++ b/db.py",
        "@@ -0,0 +1,3 @@",
        "+def find_user(cur, uid):",
        "+    return cur.execute(f'SELECT * FROM users WHERE id = {uid}')",
    ])
    findings = analyze_file_diff(parse_unified_diff(bad_diff)[0])
    assert [f.rule_id for f in findings] == ["SEC002"]

    good_diff = "\n".join([
        "diff --git a/db.py b/db.py",
        "--- /dev/null",
        "+++ b/db.py",
        "@@ -0,0 +1,3 @@",
        "+def find_user(cur, uid):",
        "+    return cur.execute('SELECT * FROM users WHERE id = ?', (uid,))",
    ])
    assert analyze_file_diff(parse_unified_diff(good_diff)[0]) == []


def test_scopes_findings_strictly_to_changed_lines():
    diff = "\n".join([
        "diff --git a/legacy.py b/legacy.py",
        "--- a/legacy.py",
        "+++ b/legacy.py",
        "@@ -1,6 +1,7 @@",
        " def legacy(val: int):",
        "+    safe = val * 2",
        "     try:",
        "         return 100 / val",
        "     except:",
        "         return 0",
    ])
    findings = analyze_file_diff(parse_unified_diff(diff)[0])
    assert findings == []


def test_detects_mutable_default_and_unclosed_file():
    diff = "\n".join([
        "diff --git a/utils.py b/utils.py",
        "--- /dev/null",
        "+++ b/utils.py",
        "@@ -0,0 +1,4 @@",
        "+def load_items(path: str, acc: list = []):",
        "+    f = open(path)",
        "+    return acc + [f.read()]",
    ])
    findings = analyze_file_diff(parse_unified_diff(diff)[0])
    rule_ids = {f.rule_id for f in findings}
    assert rule_ids == {"BUG001", "PERF001"}
