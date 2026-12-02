from __future__ import annotations

from fastapi import FastAPI, HTTPException

from app.github_client import GitHubClient
from app.reviewer import review_diff_async
from app.schemas import DiffReviewRequest, GitHubPRReviewRequest, ReviewResponse
from app.static_analyzer import RULES_CATALOG

app = FastAPI(
    title="AI PR Code Review & Test Assistant",
    version="1.0.0",
    description="Diff-scoped static AST analysis, optional LLM semantic review, and automated pytest generation.",
)


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "rules_loaded": len(RULES_CATALOG)}


@app.get("/v1/rules")
def list_rules() -> dict:
    return {"count": len(RULES_CATALOG), "rules": RULES_CATALOG}


@app.post("/v1/review/diff", response_model=ReviewResponse)
async def review_diff(payload: DiffReviewRequest) -> ReviewResponse:
    return await review_diff_async(
        diff_text=payload.diff,
        file_contents=payload.file_contents,
        use_llm=payload.use_llm,
        generate_tests=payload.generate_tests,
    )


@app.post("/v1/review/github", response_model=ReviewResponse)
async def review_github_pr(payload: GitHubPRReviewRequest) -> ReviewResponse:
    gh = GitHubClient()
    try:
        diff_text = await gh.fetch_pr_diff(payload.owner, payload.repo, payload.pr_number)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Failed to fetch PR diff: {exc}") from exc

    result = await review_diff_async(
        diff_text=diff_text,
        use_llm=payload.use_llm,
        generate_tests=payload.generate_tests,
    )

    if payload.post_comment:
        try:
            result.comment_url = await gh.upsert_pr_comment(
                payload.owner,
                payload.repo,
                payload.pr_number,
                result.markdown_report,
            )
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"Failed to post PR comment: {exc}") from exc

    return result
