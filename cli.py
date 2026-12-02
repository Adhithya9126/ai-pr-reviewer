from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

from app.reviewer import review_diff_async
from app.schemas import Severity


async def _run(args: argparse.Namespace) -> int:
    if args.github_repo and args.pr_number:
        from app.github_client import GitHubClient

        owner, repo = args.github_repo.split("/", 1)
        gh = GitHubClient()
        diff_text = await gh.fetch_pr_diff(owner, repo, args.pr_number)
    elif args.diff_file:
        diff_text = Path(args.diff_file).read_text(encoding="utf-8")
    else:
        diff_text = sys.stdin.read()

    if not diff_text.strip():
        print("Empty diff provided; nothing to review.")
        return 0

    result = await review_diff_async(
        diff_text=diff_text,
        use_llm=args.use_llm,
        generate_tests=not args.no_tests,
    )

    if args.post_comment and args.github_repo and args.pr_number:
        from app.github_client import GitHubClient

        owner, repo = args.github_repo.split("/", 1)
        gh = GitHubClient()
        result.comment_url = await gh.upsert_pr_comment(
            owner, repo, args.pr_number, result.markdown_report
        )

    if args.format == "json":
        output = json.dumps(result.model_dump(mode="json"), indent=2)
    else:
        output = result.markdown_report

    if args.output:
        Path(args.output).write_text(output, encoding="utf-8")
    else:
        print(output)

    if args.fail_on_high:
        has_blocking = any(
            f.severity in (Severity.CRITICAL, Severity.HIGH) for f in result.findings
        )
        return 1 if has_blocking else 0
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="AI PR Code Review & Test Assistant CLI")
    parser.add_argument("--diff-file", help="Path to unified git diff file (defaults to stdin)")
    parser.add_argument("--github-repo", help="GitHub repository in owner/repo format")
    parser.add_argument("--pr-number", type=int, help="Pull request number")
    parser.add_argument("--post-comment", action="store_true", help="Post markdown report to GitHub PR")
    parser.add_argument("--use-llm", action="store_true", help="Enable optional LLM semantic review")
    parser.add_argument("--no-tests", action="store_true", help="Disable pytest suggestion generation")
    parser.add_argument("--format", choices=["markdown", "json"], default="markdown")
    parser.add_argument("--output", help="Write report output to a file")
    parser.add_argument(
        "--fail-on-high",
        action="store_true",
        help="Exit with code 1 if any CRITICAL or HIGH findings are detected",
    )
    args = parser.parse_args()
    raise SystemExit(asyncio.run(_run(args)))


if __name__ == "__main__":
    main()
