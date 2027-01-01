"""Shared test setup: import path and factories of API-shaped objects."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from mailbox.config import load_settings  # noqa: E402

SETTINGS = load_settings()
REVIEWER = SETTINGS.reviewer


def pr(number=1, repo="vllm-project/vllm", title="[Bugfix] Fix a thing", state="OPEN",
       author="alice", reviews=(), commits=(), force_pushes=(), rerequests=(),
       labels=(), files=(), merged=False, created="2026-12-01T00:00:00Z", closed=None,
       draft=False, approvals=()):
    """A PR as returned by the GraphQL `pr` fragment.

    reviews: (state, submittedAt[, id]) tuples of the reviewer's reviews.
    commits: committedDate strings, or (date, parents) tuples.
    approvals: logins whose latest review (of anyone) is APPROVED.
    """
    return {
        "number": number,
        "title": title,
        "url": f"https://github.com/{repo}/pull/{number}",
        "state": state,
        "isDraft": draft,
        "merged": merged,
        "createdAt": created,
        "closedAt": closed,
        "author": {"login": author},
        "repository": {"nameWithOwner": repo},
        "labels": {"nodes": [{"name": n} for n in labels]},
        "files": {"totalCount": len(files), "nodes": [{"path": p} for p in files]},
        "latestReviews": {"nodes": [
            {"state": "APPROVED", "author": {"login": who}} for who in approvals
        ]},
        "reviews": {"nodes": [
            {"state": r[0], "submittedAt": r[1], "databaseId": r[2] if len(r) > 2 else i + 1}
            for i, r in enumerate(reviews)
        ]},
        "commits": {"nodes": [
            {"commit": {"committedDate": c if isinstance(c, str) else c[0],
                        "parents": {"totalCount": 1 if isinstance(c, str) else c[1]}}}
            for c in commits
        ]},
        "pushes": {"nodes": [{"createdAt": t} for t in force_pushes]},
        "requests": {"nodes": [
            {"createdAt": t, "requestedReviewer": {"login": who}} for who, t in rerequests
        ]},
    }


def issue(number=1, body="", user="bob", created="2026-12-20T00:00:00Z", state="open",
          labels=("review-request",), comments=0, state_reason=None, closed=None):
    return {
        "number": number,
        "body": body,
        "user": {"login": user},
        "created_at": created,
        "state": state,
        "state_reason": state_reason,
        "closed_at": closed,
        "labels": [{"name": n} for n in labels],
        "comments": comments,
    }


def form_body(prs, notes=""):
    return f"### Pull requests\n\n{prs}\n\n### Notes\n\n{notes or '_No response_'}"


def bot_comment(body, user_type="Bot", association="NONE"):
    return {"body": body, "user": {"login": "github-actions[bot]", "type": user_type},
            "author_association": association}
