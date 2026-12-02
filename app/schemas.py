from __future__ import annotations

from enum import Enum
from typing import Dict, List, Optional

from pydantic import BaseModel, Field


class Severity(str, Enum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class FindingSource(str, Enum):
    STATIC = "static"
    LLM = "llm"


class ReviewFinding(BaseModel):
    file: str
    line: int
    rule_id: str
    severity: Severity
    source: FindingSource
    title: str
    message: str
    suggestion: str


class SuggestedTest(BaseModel):
    file: str
    function_name: str
    test_code: str
    generated_by: FindingSource = FindingSource.STATIC


class DiffHunk(BaseModel):
    old_start: int
    old_count: int
    new_start: int
    new_count: int
    header: str
    lines: List[str]
    added_lines: Dict[int, str]
    new_lines: Dict[int, str]


class FileDiff(BaseModel):
    path: str
    is_new: bool = False
    is_deleted: bool = False
    hunks: List[DiffHunk] = Field(default_factory=list)
    added_lines: Dict[int, str] = Field(default_factory=dict)


class DiffReviewRequest(BaseModel):
    diff: str = Field(..., min_length=1)
    file_contents: Dict[str, str] = Field(default_factory=dict)
    use_llm: bool = False
    generate_tests: bool = True


class GitHubPRReviewRequest(BaseModel):
    owner: str = Field(..., min_length=1)
    repo: str = Field(..., min_length=1)
    pr_number: int = Field(..., ge=1)
    use_llm: bool = False
    generate_tests: bool = True
    post_comment: bool = False


class ReviewSummary(BaseModel):
    files_analyzed: int
    changed_lines: int
    total_findings: int
    critical: int = 0
    high: int = 0
    medium: int = 0
    low: int = 0
    suggested_tests_count: int = 0
    llm_used: bool = False
    llm_status: str = "disabled"
    analysis_time_ms: float = 0.0


class ReviewResponse(BaseModel):
    summary: ReviewSummary
    findings: List[ReviewFinding] = Field(default_factory=list)
    suggested_tests: List[SuggestedTest] = Field(default_factory=list)
    markdown_report: str = ""
    comment_url: Optional[str] = None
