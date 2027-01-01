"""Minimal GitHub REST + GraphQL client (standard library only)."""

from __future__ import annotations

import json
import os
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from .refs import PRRef

API = "https://api.github.com"


class GitHubError(RuntimeError):
    pass


def _gh_login_token() -> str:
    try:
        return subprocess.run(
            ["gh", "auth", "token"], capture_output=True, text=True, check=True
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError) as e:
        raise GitHubError("no token: set MAILBOX_TOKEN / GITHUB_TOKEN or log in with gh") from e


def default_tokens() -> tuple[str, str]:
    """(read token, write token).

    Reads (search, PR details) need a user token: the Actions GITHUB_TOKEN
    is an app token whose search only covers this repository. Writes (issue
    comments, labels) use GITHUB_TOKEN so they come from github-actions[bot].
    Each falls back to the other, then to the local `gh` login.
    """
    read = os.environ.get("MAILBOX_TOKEN") or os.environ.get("GITHUB_TOKEN")
    write = os.environ.get("GITHUB_TOKEN") or os.environ.get("MAILBOX_TOKEN")
    if read and write:
        return read, write
    token = _gh_login_token()
    return read or token, write or token


class GitHub:
    def __init__(self, tokens: tuple[str, str] | None = None, dry_run: bool = False):
        self.read_token, self.write_token = tokens or default_tokens()
        self.dry_run = dry_run
        self.writes: list[str] = []  # description of every write, for logs

    # ---- transport -------------------------------------------------------

    def _request(self, method: str, url: str, body: Any = None, write: bool = False) -> Any:
        if not url.startswith("http"):
            url = API + url
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, method=method)
        token = self.write_token if write else self.read_token
        req.add_header("Authorization", f"Bearer {token}")
        req.add_header("Accept", "application/vnd.github+json")
        req.add_header("X-GitHub-Api-Version", "2022-11-28")
        if data is not None:
            req.add_header("Content-Type", "application/json")
        for attempt in range(4):
            try:
                with urllib.request.urlopen(req, timeout=60) as resp:
                    raw = resp.read()
                    return json.loads(raw) if raw else None
            except urllib.error.HTTPError as e:
                detail = e.read().decode(errors="replace")[:500]
                retry = e.code in (502, 503, 504) or (
                    e.code in (403, 429) and "rate limit" in detail.lower()
                )
                if retry and attempt < 3:
                    time.sleep(10 * (attempt + 1))
                    continue
                raise GitHubError(f"{method} {url}: {e.code} {detail}") from e
            except urllib.error.URLError as e:
                if attempt < 3:
                    time.sleep(5 * (attempt + 1))
                    continue
                raise GitHubError(f"{method} {url}: {e}") from e
        raise AssertionError("unreachable")

    def get(self, path: str, **params: Any) -> Any:
        if params:
            path += "?" + urllib.parse.urlencode(params)
        return self._request("GET", path)

    def get_all(self, path: str, **params: Any) -> list:
        params.setdefault("per_page", 100)
        items: list = []
        page = 1
        while True:
            chunk = self.get(path, page=page, **params)
            items.extend(chunk)
            if len(chunk) < params["per_page"]:
                return items
            page += 1

    def graphql(self, query: str, **variables: Any) -> dict:
        out = self._request("POST", "/graphql", {"query": query, "variables": variables})
        if out.get("errors"):
            # Missing PRs come back as NOT_FOUND errors with partial data.
            fatal = [e for e in out["errors"] if e.get("type") != "NOT_FOUND"]
            if fatal or out.get("data") is None:
                raise GitHubError(f"graphql: {out['errors']}")
        return out["data"]

    def _write(self, method: str, path: str, body: Any, what: str) -> Any:
        self.writes.append(what)
        if self.dry_run:
            print(f"[dry-run] {what}")
            return None
        print(what)
        return self._request(method, path, body, write=True)

    # ---- reads -----------------------------------------------------------

    def search_count(self, query: str) -> int:
        return self.get("/search/issues", q=query, per_page=1)["total_count"]

    def search_prs(self, query: str) -> list[PRRef]:
        """All PRs matching a search query (up to the API limit of 1000)."""
        refs: list[PRRef] = []
        page = 1
        while True:
            out = self.get("/search/issues", q=query, per_page=100, page=page)
            for item in out["items"]:
                repo = item["repository_url"].split("/repos/", 1)[1]
                refs.append(PRRef(repo, item["number"]))
            if len(out["items"]) < 100 or page * 100 >= min(out["total_count"], 1000):
                return refs
            page += 1

    def issues(self, repo: str, label: str, state: str, since: str | None = None) -> list[dict]:
        params: dict[str, Any] = {"labels": label, "state": state}
        if since:
            params["since"] = since
        return [
            i for i in self.get_all(f"/repos/{repo}/issues", **params)
            if "pull_request" not in i
        ]

    def comments(self, repo: str, issue: int) -> list[dict]:
        return self.get_all(f"/repos/{repo}/issues/{issue}/comments")

    def fetch_prs(self, refs: list[PRRef], reviewer: str, batch: int = 20) -> dict[PRRef, dict | None]:
        """Fetch PR details (see PR_FIELDS) for many PRs, batched with aliases."""
        result: dict[PRRef, dict | None] = {}
        refs = list(dict.fromkeys(refs))
        for start in range(0, len(refs), batch):
            chunk = refs[start:start + batch]
            parts = []
            for i, ref in enumerate(chunk):
                owner, name = ref.repo.split("/")
                parts.append(
                    f'r{i}: repository(owner: {json.dumps(owner)}, name: {json.dumps(name)}) '
                    f'{{ pullRequest(number: {ref.number}) {{ ...pr }} }}'
                )
            query = (
                "query($reviewer: String!) {\n" + "\n".join(parts) + "\n}\n" + PR_FRAGMENT
            )
            data = self.graphql(query, reviewer=reviewer)
            for i, ref in enumerate(chunk):
                repo_data = data.get(f"r{i}")
                result[ref] = (repo_data or {}).get("pullRequest")
        # GraphQL returns at most 100 files; complete the list for larger open
        # PRs (REST lists up to 3000), so path rules see every changed file.
        # Merged PRs keep the first 100 (only used for grouping).
        for ref, pr in result.items():
            files = (pr or {}).get("files") or {}
            if (pr or {}).get("state") == "OPEN" and \
                    files.get("totalCount", 0) > len(files.get("nodes") or []):
                rest = self.get_all(f"/repos/{ref.repo}/pulls/{ref.number}/files")
                files["nodes"] = [{"path": f["filename"]} for f in rest]
        return result

    # ---- writes ----------------------------------------------------------

    def comment(self, repo: str, issue: int, body: str) -> None:
        self._write("POST", f"/repos/{repo}/issues/{issue}/comments",
                    {"body": body}, f"comment on {repo}#{issue}")

    def add_labels(self, repo: str, issue: int, labels: list[str]) -> None:
        self._write("POST", f"/repos/{repo}/issues/{issue}/labels",
                    {"labels": labels}, f"label {repo}#{issue} with {labels}")

    def close_issue(self, repo: str, issue: int, reason: str) -> None:
        # reason: completed | not_planned | duplicate
        self._write("PATCH", f"/repos/{repo}/issues/{issue}",
                    {"state": "closed", "state_reason": reason},
                    f"close {repo}#{issue} as {reason}")

    def ensure_label(self, repo: str, name: str, color: str, description: str) -> None:
        try:
            self.get(f"/repos/{repo}/labels/{urllib.parse.quote(name, safe='')}")
        except GitHubError as e:
            if ": 404 " not in str(e):
                raise
            self._write("POST", f"/repos/{repo}/labels",
                        {"name": name, "color": color, "description": description},
                        f"create label {name!r} in {repo}")


PR_FRAGMENT = """
fragment pr on PullRequest {
  number
  title
  url
  state
  isDraft
  merged
  createdAt
  closedAt
  author { login }
  repository { nameWithOwner }
  labels(first: 50) { nodes { name } }
  files(first: 100) { totalCount nodes { path } }
  reviews(author: $reviewer, last: 50) {
    nodes { databaseId state submittedAt }
  }
  latestReviews(first: 100) { nodes { state author { login } } }
  commits(last: 20) { nodes { commit { committedDate parents { totalCount } } } }
  pushes: timelineItems(last: 5, itemTypes: [HEAD_REF_FORCE_PUSHED_EVENT]) {
    nodes { ... on HeadRefForcePushedEvent { createdAt } }
  }
  requests: timelineItems(last: 100, itemTypes: [REVIEW_REQUESTED_EVENT]) {
    nodes {
      ... on ReviewRequestedEvent {
        createdAt
        requestedReviewer { ... on User { login } }
      }
    }
  }
}
"""
