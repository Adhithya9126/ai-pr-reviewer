from __future__ import annotations

import json
from typing import List, Tuple

from app.config import Settings, get_settings
from app.schemas import FileDiff, FindingSource, ReviewFinding, Severity

SYSTEM_PROMPT = (
    "You are a strict senior software engineer reviewing ONLY changed lines in a Git pull request. "
    "Static analysis rules have already run; do NOT duplicate them. "
    "Focus exclusively on logic defects, off-by-one errors, unhandled None values, race conditions, "
    "or broken edge cases. Return ONLY valid JSON matching: "
    '{"findings": [{"file": "...", "line": 12, "severity": "high|medium|low", '
    '"title": "...", "message": "...", "suggestion": "..."}]}. '
    'If no real defect exists, return {"findings": []}.'
)


def _build_user_prompt(file_diffs: List[FileDiff], existing_findings: List[ReviewFinding]) -> str:
    sections: List[str] = []
    for fd in file_diffs:
        if not fd.added_lines:
            continue
        lines_block = "\n".join(f"{ln}: +{code}" for ln, code in sorted(fd.added_lines.items()))
        sections.append(f"File: {fd.path}\nAdded lines:\n{lines_block}")

    existing_block = "\n".join(
        f"- {f.file}:{f.line} [{f.rule_id}] {f.title}" for f in existing_findings
    ) or "None"

    return (
        "Changed PR hunks:\n\n"
        + "\n\n".join(sections)
        + f"\n\nAlready reported by deterministic static rules (do not repeat):\n{existing_block}"
    )


def _parse_severity(raw: str) -> Severity:
    mapping = {
        "critical": Severity.CRITICAL,
        "high": Severity.HIGH,
        "medium": Severity.MEDIUM,
        "low": Severity.LOW,
    }
    return mapping.get(str(raw).strip().lower(), Severity.MEDIUM)


def filter_grounded_findings(
    raw_items: list,
    file_diffs: List[FileDiff],
    existing_findings: List[ReviewFinding],
) -> List[ReviewFinding]:
    valid_lines_by_file = {fd.path: set(fd.added_lines.keys()) for fd in file_diffs}
    existing_locations = {(f.file, f.line) for f in existing_findings}
    grounded: List[ReviewFinding] = []

    for idx, item in enumerate(raw_items, start=1):
        if not isinstance(item, dict):
            continue
        path = str(item.get("file", "")).strip()
        try:
            line = int(item.get("line", 0))
        except (TypeError, ValueError):
            continue

        allowed_lines = valid_lines_by_file.get(path)
        if not allowed_lines:
            continue
        if not any(abs(line - changed_ln) <= 2 for changed_ln in allowed_lines):
            continue
        if (path, line) in existing_locations:
            continue

        title = str(item.get("title", "Semantic issue")).strip()[:120]
        message = str(item.get("message", "")).strip()
        suggestion = str(item.get("suggestion", "Review and add unit test coverage.")).strip()
        if not message:
            continue

        grounded.append(
            ReviewFinding(
                file=path,
                line=line,
                rule_id=f"LLM{idx:03d}",
                severity=_parse_severity(item.get("severity", "medium")),
                source=FindingSource.LLM,
                title=title,
                message=message,
                suggestion=suggestion,
            )
        )
    return grounded


async def run_llm_review(
    file_diffs: List[FileDiff],
    existing_findings: List[ReviewFinding],
    settings: Settings | None = None,
) -> Tuple[List[ReviewFinding], str]:
    import httpx

    cfg = settings or get_settings()
    prompt = _build_user_prompt(file_diffs, existing_findings)

    try:
        async with httpx.AsyncClient(timeout=cfg.llm_timeout_seconds) as client:
            if cfg.llm_provider == "openai":
                if not cfg.openai_api_key:
                    return [], "skipped: OPENAI_API_KEY not configured"
                resp = await client.post(
                    f"{cfg.openai_base_url}/chat/completions",
                    headers={"Authorization": f"Bearer {cfg.openai_api_key}"},
                    json={
                        "model": cfg.openai_model,
                        "temperature": 0.1,
                        "response_format": {"type": "json_object"},
                        "messages": [
                            {"role": "system", "content": SYSTEM_PROMPT},
                            {"role": "user", "content": prompt},
                        ],
                    },
                )
                resp.raise_for_status()
                content = resp.json()["choices"][0]["message"]["content"]
            else:
                resp = await client.post(
                    f"{cfg.ollama_base_url}/api/chat",
                    json={
                        "model": cfg.ollama_model,
                        "stream": False,
                        "format": "json",
                        "options": {"temperature": 0.1},
                        "messages": [
                            {"role": "system", "content": SYSTEM_PROMPT},
                            {"role": "user", "content": prompt},
                        ],
                    },
                )
                resp.raise_for_status()
                content = resp.json()["message"]["content"]

        parsed = json.loads(content)
        raw_findings = parsed.get("findings", [])
        if not isinstance(raw_findings, list):
            return [], "ok (no structured findings)"
        grounded = filter_grounded_findings(raw_findings, file_diffs, existing_findings)
        return grounded, f"ok ({cfg.llm_provider})"
    except Exception as exc:
        return [], f"fallback-static-only ({type(exc).__name__}: {exc})"
