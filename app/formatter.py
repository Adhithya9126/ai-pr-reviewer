from __future__ import annotations

from typing import List

from app.schemas import ReviewFinding, ReviewSummary, SuggestedTest

COMMENT_MARKER = "<!-- ai-pr-reviewer-report -->"


def render_markdown_report(
    summary: ReviewSummary,
    findings: List[ReviewFinding],
    suggested_tests: List[SuggestedTest],
) -> str:
    lines: List[str] = [
        COMMENT_MARKER,
        "## AI PR Code Review & Test Report",
        "",
        "| Metric | Value |",
        "|---|---|",
        f"| Files Analyzed | `{summary.files_analyzed}` |",
        f"| Changed Lines | `{summary.changed_lines}` |",
        f"| Findings | `{summary.total_findings}` (Critical: {summary.critical}, High: {summary.high}, Medium: {summary.medium}, Low: {summary.low}) |",
        f"| Suggested Tests | `{summary.suggested_tests_count}` |",
        f"| LLM Semantic Pass | `{summary.llm_status}` |",
        f"| Analysis Time | `{summary.analysis_time_ms:.2f} ms` |",
        "",
    ]

    if not findings:
        lines.append("### Findings")
        lines.append("No defects detected on changed lines.")
    else:
        lines.append("### Findings")
        for f in findings:
            badge = f.severity.value.upper()
            lines.append(
                f"- **[{badge}] `{f.rule_id}`** `{f.file}:{f.line}` — **{f.title}** ({f.source.value})"
            )
            lines.append(f"  - {f.message}")
            lines.append(f"  - **Fix:** {f.suggestion}")

    if suggested_tests:
        lines.append("")
        lines.append("### Suggested Pytest Cases")
        for t in suggested_tests:
            lines.append(f"<details><summary><code>{t.file} :: {t.function_name}()</code></summary>")
            lines.append("")
            lines.append("```python")
            lines.append(t.test_code)
            lines.append("```")
            lines.append("</details>")

    return "\n".join(lines)
