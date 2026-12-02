from __future__ import annotations

import time
from typing import Dict, List

from app.diff_parser import parse_unified_diff
from app.formatter import render_markdown_report
from app.schemas import (
    ReviewFinding,
    ReviewResponse,
    ReviewSummary,
    Severity,
    SuggestedTest,
)
from app.static_analyzer import analyze_file_diff
from app.test_generator import generate_tests_for_diff

SEVERITY_ORDER = {
    Severity.CRITICAL: 0,
    Severity.HIGH: 1,
    Severity.MEDIUM: 2,
    Severity.LOW: 3,
}


def review_diff_sync(
    diff_text: str,
    file_contents: Dict[str, str] | None = None,
    generate_tests: bool = True,
) -> ReviewResponse:
    started = time.perf_counter()
    contents = file_contents or {}
    file_diffs = parse_unified_diff(diff_text)

    findings: List[ReviewFinding] = []
    suggested_tests: List[SuggestedTest] = []
    total_changed_lines = 0

    for fd in file_diffs:
        total_changed_lines += len(fd.added_lines)
        full_src = contents.get(fd.path)
        findings.extend(analyze_file_diff(fd, full_source=full_src))
        if generate_tests:
            suggested_tests.extend(generate_tests_for_diff(fd, full_source=full_src))

    findings.sort(key=lambda f: (SEVERITY_ORDER[f.severity], f.file, f.line, f.rule_id))
    elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)

    summary = ReviewSummary(
        files_analyzed=len(file_diffs),
        changed_lines=total_changed_lines,
        total_findings=len(findings),
        critical=sum(1 for f in findings if f.severity == Severity.CRITICAL),
        high=sum(1 for f in findings if f.severity == Severity.HIGH),
        medium=sum(1 for f in findings if f.severity == Severity.MEDIUM),
        low=sum(1 for f in findings if f.severity == Severity.LOW),
        suggested_tests_count=len(suggested_tests),
        llm_used=False,
        llm_status="disabled",
        analysis_time_ms=elapsed_ms,
    )
    markdown = render_markdown_report(summary, findings, suggested_tests)
    return ReviewResponse(
        summary=summary,
        findings=findings,
        suggested_tests=suggested_tests,
        markdown_report=markdown,
    )


async def review_diff_async(
    diff_text: str,
    file_contents: Dict[str, str] | None = None,
    use_llm: bool = False,
    generate_tests: bool = True,
) -> ReviewResponse:
    started = time.perf_counter()
    contents = file_contents or {}
    file_diffs = parse_unified_diff(diff_text)

    findings: List[ReviewFinding] = []
    suggested_tests: List[SuggestedTest] = []
    total_changed_lines = 0

    for fd in file_diffs:
        total_changed_lines += len(fd.added_lines)
        full_src = contents.get(fd.path)
        findings.extend(analyze_file_diff(fd, full_source=full_src))
        if generate_tests:
            suggested_tests.extend(generate_tests_for_diff(fd, full_source=full_src))

    llm_status = "disabled"
    llm_used = False
    if use_llm and total_changed_lines > 0:
        from app.llm_reviewer import run_llm_review

        llm_findings, llm_status = await run_llm_review(file_diffs, findings)
        llm_used = llm_status.startswith("ok")
        findings.extend(llm_findings)

    findings.sort(key=lambda f: (SEVERITY_ORDER[f.severity], f.file, f.line, f.rule_id))
    elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)

    summary = ReviewSummary(
        files_analyzed=len(file_diffs),
        changed_lines=total_changed_lines,
        total_findings=len(findings),
        critical=sum(1 for f in findings if f.severity == Severity.CRITICAL),
        high=sum(1 for f in findings if f.severity == Severity.HIGH),
        medium=sum(1 for f in findings if f.severity == Severity.MEDIUM),
        low=sum(1 for f in findings if f.severity == Severity.LOW),
        suggested_tests_count=len(suggested_tests),
        llm_used=llm_used,
        llm_status=llm_status,
        analysis_time_ms=elapsed_ms,
    )
    markdown = render_markdown_report(summary, findings, suggested_tests)
    return ReviewResponse(
        summary=summary,
        findings=findings,
        suggested_tests=suggested_tests,
        markdown_report=markdown,
    )
