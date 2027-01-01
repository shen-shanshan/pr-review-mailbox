"""Review status of a PR (docs/DESIGN.md §6)."""

from __future__ import annotations

from .required import RequiredTeam, missing_team_approvals

QUEUED = "queued"
NEEDS_REREVIEW = "needs_rereview"
WAITING_ON_AUTHOR = "waiting_on_author"
WAITING_ON_CI = "waiting_on_ci"
APPROVED = "approved"
DONE = "done"

STATUSES = [
    (QUEUED, "Queued"),
    (NEEDS_REREVIEW, "Needs re-review"),
    (WAITING_ON_AUTHOR, "Waiting on author"),
    (WAITING_ON_CI, "Waiting on CI maintainers"),
    (APPROVED, "Approved"),
    (DONE, "Recently done"),
]

# Review states that count as "the reviewer reviewed this PR".
_REVIEWED = {"APPROVED", "CHANGES_REQUESTED", "COMMENTED", "DISMISSED"}


def reviews(pr: dict) -> list[dict]:
    """The reviewer's submitted reviews, oldest first."""
    nodes = (pr.get("reviews") or {}).get("nodes") or []
    done = [r for r in nodes if r.get("state") in _REVIEWED and r.get("submittedAt")]
    return sorted(done, key=lambda r: r["submittedAt"])


def last_push_at(pr: dict) -> str | None:
    """Latest push time: committer date of the last non-merge commit, or a
    force push. Merging the base branch into the PR does not count."""
    times = [
        n["commit"]["committedDate"]
        for n in (pr.get("commits") or {}).get("nodes") or []
        if n.get("commit")
        and ((n["commit"].get("parents") or {}).get("totalCount") or 1) < 2
    ]
    times += [
        n["createdAt"] for n in (pr.get("pushes") or {}).get("nodes") or []
        if n.get("createdAt")
    ]
    return max(times) if times else None


def rerequested_after(pr: dict, reviewer: str, since: str) -> bool:
    for n in (pr.get("requests") or {}).get("nodes") or []:
        who = (n.get("requestedReviewer") or {}).get("login") or ""
        if who.lower() == reviewer.lower() and n.get("createdAt", "") > since:
            return True
    return False


def compute_status(pr: dict, reviewer: str, teams: list[RequiredTeam] = ()) -> str:
    if pr.get("state") != "OPEN":
        return DONE
    done = reviews(pr)
    if not done:
        return QUEUED
    last = done[-1]["submittedAt"]
    if rerequested_after(pr, reviewer, last):
        return NEEDS_REREVIEW
    # An approval stands through later pushes; only a re-request reopens it.
    decisive = [r for r in done if r["state"] in ("APPROVED", "CHANGES_REQUESTED", "DISMISSED")]
    if decisive and decisive[-1]["state"] == "APPROVED":
        # Approved by the reviewer, but a ruleset still needs a team's approval.
        return WAITING_ON_CI if missing_team_approvals(pr, list(teams)) else APPROVED
    push = last_push_at(pr)
    if push and push > last:
        return NEEDS_REREVIEW
    return WAITING_ON_AUTHOR
