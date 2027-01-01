"""Review request issues: parsing, validation and the per-run decisions
(acknowledge / duplicate / reject / reviewed / finished), docs/DESIGN.md §5.

Everything here is pure: `decide()` returns what to post, and `sync.py`
performs it. State lives in hidden markers of earlier bot comments, so the
same input never produces the same comment twice.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field

from .config import Settings
from .refs import PRRef, find_refs, parse_request_body, unparsed_lines
from .status import STATUSES, QUEUED, reviews

_MARKER_RE = re.compile(r"<!-- mailbox:([a-z]+):([^\s>]+) -->")
_TRUSTED_ASSOCIATIONS = {"OWNER", "MEMBER", "COLLABORATOR"}
_STATUS_NAMES = dict(STATUSES)
_REVIEW_WORDS = {
    "APPROVED": "approved",
    "CHANGES_REQUESTED": "changes requested",
    "COMMENTED": "commented",
    "DISMISSED": "review dismissed",
}


def marker(kind: str, key: str) -> str:
    return f"<!-- mailbox:{kind}:{key} -->"


def is_trusted(comment: dict) -> bool:
    """Only comments of bots or repo members may carry state markers, so a
    requester cannot forge them."""
    user = comment.get("user") or {}
    return user.get("type") == "Bot" or comment.get("author_association") in _TRUSTED_ASSOCIATIONS


def line_key(line: str) -> str:
    return hashlib.sha1(line.encode()).hexdigest()[:12]


@dataclass
class RequestIssue:
    number: int
    requester: str
    created_at: str
    state: str  # open | closed
    state_reason: str | None
    closed_at: str | None
    notes: str
    refs: list[PRRef]  # canonical repo names when allowed, else as written
    unparsed: list[str]
    markers: set[tuple[str, str]] = field(default_factory=set)
    labels: set[str] = field(default_factory=set)

    @classmethod
    def from_api(cls, issue: dict, comments: list[dict], settings: Settings) -> "RequestIssue":
        prs_text, notes = parse_request_body(issue.get("body") or "")
        refs = []
        for ref in find_refs(prs_text):
            repo = settings.canonical_repo(ref.repo)
            refs.append(PRRef(repo, ref.number) if repo else ref)
        markers: set[tuple[str, str]] = set()
        for c in comments:
            if is_trusted(c):
                markers.update(_MARKER_RE.findall(c.get("body") or ""))
        return cls(
            number=issue["number"],
            requester=(issue.get("user") or {}).get("login", ""),
            created_at=issue["created_at"],
            state=issue["state"],
            state_reason=issue.get("state_reason"),
            closed_at=issue.get("closed_at"),
            notes=notes,
            refs=refs,
            unparsed=unparsed_lines(prs_text),
            markers=markers,
            labels={label["name"] for label in issue.get("labels") or []},
        )

    def acked(self, ref: PRRef) -> bool:
        return ("ack", str(ref)) in self.markers


@dataclass
class Decision:
    issue: int
    body: str | None = None  # comment to post, None = nothing new
    labels: list[str] = field(default_factory=list)
    close_reason: str | None = None  # completed | not_planned | duplicate
    accepted: list[PRRef] = field(default_factory=list)  # PRs this issue owns


def rejection(ref: PRRef, pr: dict | None, settings: Settings) -> str | None:
    """Why a not yet acknowledged PR cannot be queued, or None if it can."""
    if settings.canonical_repo(ref.repo) is None:
        allowed = ", ".join(settings.repo_names.values())
        return f"not in an allowed repository ({allowed})"
    if pr is None:
        return "not found, or not a pull request"
    if pr.get("state") != "OPEN":
        return "already merged" if pr.get("merged") else "already closed"
    if ((pr.get("author") or {}).get("login") or "").lower() == settings.reviewer.lower():
        return f"authored by @{settings.reviewer}"
    return None


def owned_refs(issues: list[RequestIssue], prs: dict[PRRef, dict | None],
               settings: Settings) -> dict[PRRef, int]:
    """Map each requested PR to the open issue that holds it: the earliest
    VIP request, else the earliest request. A VIP re-requesting a PR that a
    non-VIP requested first takes it over, so the PR moves to the front."""
    def order(issue: RequestIssue) -> tuple:
        return (not settings.is_vip(issue.requester), issue.created_at, issue.number)

    owner: dict[PRRef, int] = {}
    for issue in sorted(issues, key=order):
        for ref in issue.refs:
            if ref in owner:
                continue
            if issue.acked(ref) or rejection(ref, prs.get(ref), settings) is None:
                owner[ref] = issue.number
    return owner


def _queue_text(ref: PRRef, status: dict[PRRef, str], positions: dict[PRRef, int],
                queue_len: int) -> str:
    if status.get(ref) == QUEUED and ref in positions:
        return f"#{positions[ref]} of {queue_len} in the queue"
    return "status: " + _STATUS_NAMES.get(status.get(ref, ""), "tracked")


def _safe(text: str, limit: int = 100) -> str:
    text = text.replace("`", "'").replace("\n", " ")
    return text if len(text) <= limit else text[: limit - 1] + "…"


def decide(issue: RequestIssue, owner: dict[PRRef, int], prs: dict[PRRef, dict | None],
           status: dict[PRRef, str], positions: dict[PRRef, int], queue_len: int,
           settings: Settings) -> Decision:
    """What to do with one open request issue in this run."""
    d = Decision(issue.number)
    reviewer = settings.reviewer
    new_markers: list[str] = []
    accepted, duplicates, rejected, reviewed = [], [], [], []

    mine = [r for r in issue.refs if owner.get(r) == issue.number]
    d.accepted = mine
    for ref in mine:
        if not issue.acked(ref):
            accepted.append(f"- {ref.url} — {_queue_text(ref, status, positions, queue_len)}")
            new_markers.append(marker("ack", str(ref)))

    for ref in issue.refs:
        if ref in mine:
            continue
        if ref in owner:
            if ("dup", str(ref)) not in issue.markers:
                duplicates.append(f"- {ref.url} — already requested in #{owner[ref]}")
                new_markers.append(marker("dup", str(ref)))
            continue
        reason = rejection(ref, prs.get(ref), settings)
        key = line_key(str(ref))
        if reason and ("reject", key) not in issue.markers:
            rejected.append(f"- `{_safe(str(ref))}` — {reason}")
            new_markers.append(marker("reject", key))
    for line in issue.unparsed:
        key = line_key(line)
        if ("reject", key) not in issue.markers:
            rejected.append(f"- `{_safe(line)}` — not a pull request link or `owner/repo#number`")
            new_markers.append(marker("reject", key))

    for ref in mine:
        for r in reviews(prs.get(ref) or {}):
            key = f"{ref}:{r['databaseId']}"
            if r["submittedAt"] > issue.created_at and ("reviewed", key) not in issue.markers:
                word = _REVIEW_WORDS.get(r["state"], r["state"].lower())
                reviewed.append(f"- {ref.url} — @{reviewer} reviewed: {word}")
                new_markers.append(marker("reviewed", key))

    finished = bool(mine) and all((prs.get(r) or {}).get("state") not in (None, "OPEN")
                                  for r in mine)
    if not mine:
        if duplicates or any(k == "dup" for k, _ in issue.markers):
            d.close_reason = "duplicate"
            d.labels.append("duplicate")
        else:
            d.close_reason = "not_planned"
            d.labels.append("invalid")
    elif finished:
        d.close_reason = "completed"
        new_markers.append(marker("done", str(issue.number)))

    repo_labels = {f"repo:{settings.short(r.repo)}" for r in mine}
    d.labels += sorted(repo_labels - issue.labels)

    if not new_markers and not d.close_reason:
        return d

    parts = []
    if accepted:
        parts.append(f"Thanks @{issue.requester}! Added to @{reviewer}'s review queue:\n\n"
                     + "\n".join(accepted))
        if settings.is_vip(issue.requester):
            parts.append(f"@{issue.requester}, you are a VIP of this project, so your "
                         "pull requests are placed at the front of the queue.")
    if duplicates:
        parts.append("Already in the queue through another request:\n\n" + "\n".join(duplicates))
    if rejected:
        parts.append("Not accepted:\n\n" + "\n".join(rejected))
    if reviewed:
        parts.append(f"@{issue.requester} new review:\n\n" + "\n".join(reviewed))
    if d.close_reason == "completed":
        parts.append("All pull requests of this request are merged or closed, "
                     "so this issue is closed. Thanks!")
    elif d.close_reason == "duplicate":
        parts.append("Every pull request here is already requested, so this issue "
                     "is closed as a duplicate.")
    elif d.close_reason == "not_planned":
        parts.append("No pull request in this issue can be queued, so it is closed. "
                     "Please open a new request with a link to an open PR in an "
                     "allowed repository.")
    parts.append(f"Live queue: {settings.site_url}")
    d.body = "\n\n".join(parts) + "\n\n" + "\n".join(new_markers)
    return d
