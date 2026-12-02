from app.diff_parser import parse_unified_diff
from app.llm_reviewer import filter_grounded_findings
from app.schemas import FindingSource, ReviewFinding, Severity


def test_filter_grounded_findings_drops_hallucinated_files_lines_and_duplicates():
    diff = "\n".join([
        "diff --git a/app/calc.py b/app/calc.py",
        "--- /dev/null",
        "+++ b/app/calc.py",
        "@@ -0,0 +1,4 @@",
        "+def divide(a: float, b: float) -> float:",
        "+    return a / b",
    ])
    file_diffs = parse_unified_diff(diff)
    existing = [
        ReviewFinding(
            file="app/calc.py",
            line=1,
            rule_id="BUG001",
            severity=Severity.MEDIUM,
            source=FindingSource.STATIC,
            title="Duplicate location",
            message="Already flagged",
            suggestion="Fix",
        )
    ]

    raw_llm_output = [
        {"file": "app/ghost.py", "line": 2, "severity": "high", "title": "Fake file", "message": "Hallucinated"},
        {"file": "app/calc.py", "line": 99, "severity": "high", "title": "Out of diff", "message": "Hallucinated line"},
        {"file": "app/calc.py", "line": 1, "severity": "medium", "title": "Duplicate", "message": "Already reported"},
        {"file": "app/calc.py", "line": 2, "severity": "high", "title": "ZeroDivisionError", "message": "b can be zero", "suggestion": "Guard b == 0"},
    ]

    grounded = filter_grounded_findings(raw_llm_output, file_diffs, existing)
    assert len(grounded) == 1
    assert grounded[0].file == "app/calc.py"
    assert grounded[0].line == 2
    assert grounded[0].title == "ZeroDivisionError"
