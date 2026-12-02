from __future__ import annotations

from typing import Optional

import httpx

from app.config import Settings, get_settings
from app.formatter import COMMENT_MARKER


class GitHubClient:
    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def _headers(self, accept: str = "application/vnd.github+json") -> dict:
        headers = {
            "Accept": accept,
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if self.settings.github_token:
            headers["Authorization"] = f"Bearer {self.settings.github_token}"
        return headers

    async def fetch_pr_diff(self, owner: str, repo: str, pr_number: int) -> str:
        url = f"{self.settings.github_api_base}/repos/{owner}/{repo}/pulls/{pr_number}"
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.get(url, headers=self._headers("application/vnd.github.v3.diff"))
            resp.raise_for_status()
            return resp.text

    async def upsert_pr_comment(self, owner: str, repo: str, pr_number: int, body: str) -> Optional[str]:
        if not self.settings.github_token:
            raise ValueError("GITHUB_TOKEN is required to post pull request comments.")

        comments_url = f"{self.settings.github_api_base}/repos/{owner}/{repo}/issues/{pr_number}/comments"
        async with httpx.AsyncClient(timeout=20.0) as client:
            existing_resp = await client.get(comments_url, headers=self._headers())
            existing_resp.raise_for_status()
            existing_id = None
            for comment in existing_resp.json():
                if COMMENT_MARKER in str(comment.get("body", "")):
                    existing_id = comment.get("id")
                    break

            if existing_id is not None:
                patch_url = f"{self.settings.github_api_base}/repos/{owner}/{repo}/issues/comments/{existing_id}"
                resp = await client.patch(patch_url, headers=self._headers(), json={"body": body})
            else:
                resp = await client.post(comments_url, headers=self._headers(), json={"body": body})
            resp.raise_for_status()
            return resp.json().get("html_url")
