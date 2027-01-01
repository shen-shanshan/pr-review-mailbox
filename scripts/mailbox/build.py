"""Assembly of the tracked PR set and of site/data.json (docs/DESIGN.md §9.1)."""

from __future__ import annotations

from dataclasses import dataclass, field

from .classify import OTHER, classify
from .config import Override, Settings
from .intake import RequestIssue
from .refs import PRRef
from .required import RequiredTeam, missing_team_approvals
from .status import QUEUED, STATUSES, WAITING_ON_CI, compute_status, last_push_at, reviews

NOTES_LIMIT = 200


@dataclass
class Tracked:
    ref: PRRef
    pr: dict
    sources: set[str] = field(default_factory=set)
    requests: list[RequestIssue] = field(default_factory=list)
    override: Override | None = None


def request_time(t: Tracked) -> str:
    """Earliest of: request issues, manual add, first review (§6)."""
    times = [i.created_at for i in t.requests]
    if t.override and t.override.add:
        times.append(t.override.added_at or t.pr["createdAt"])
    done = reviews(t.pr)
    if done:
        times.append(done[0]["submittedAt"])
    return min(times) if times else t.pr["createdAt"]


def is_vip(t: Tracked, settings: Settings) -> bool:
    """Requested by a VIP (the requester decides, not the PR author)."""
    return any(settings.is_vip(i.requester) for i in t.requests)


def queue_positions(tracked: list[Tracked], status: dict[PRRef, str],
                    settings: Settings) -> dict[PRRef, int]:
    """VIP requests first, then everything by request time."""
    queued = sorted((t for t in tracked if status[t.ref] == QUEUED),
                    key=lambda t: (not is_vip(t, settings), request_time(t), str(t.ref)))
    return {t.ref: i + 1 for i, t in enumerate(queued)}


def _truncate(text: str) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= NOTES_LIMIT else text[: NOTES_LIMIT - 1] + "…"


def build_data(tracked: list[Tracked], status: dict[PRRef, str],
               dimensions: list[dict], settings: Settings, generated_at: str,
               teams: list[RequiredTeam] = ()) -> dict:
    teams = list(teams)
    positions = queue_positions(tracked, status, settings)
    prs = []
    for t in tracked:
        pr = t.pr
        tags = classify(pr, dimensions)
        if t.override:
            tags.update({k: v or [OTHER] for k, v in t.override.groups.items()})
        tags = {"status": [status[t.ref]], "repo": [settings.short(t.ref.repo)], **tags}
        done = reviews(pr)
        prs.append({
            "repo": t.ref.repo,
            "number": t.ref.number,
            "title": pr["title"],
            "url": t.ref.url,
            "author": (pr.get("author") or {}).get("login", "ghost"),
            "draft": bool(pr.get("isDraft")),
            "state": pr["state"].lower(),
            "merged": bool(pr.get("merged")),
            "created_at": pr["createdAt"],
            "closed_at": pr.get("closedAt"),
            "status": status[t.ref],
            "queue_position": positions.get(t.ref),
            "sources": sorted(t.sources),
            "requests": [
                {"issue": i.number, "requester": i.requester,
                 "vip": settings.is_vip(i.requester),
                 "created_at": i.created_at, "notes": _truncate(i.notes)}
                for i in sorted(t.requests, key=lambda i: i.created_at)
            ],
            "requested_at": request_time(t),
            "vip": is_vip(t, settings),
            "last_review": ({"state": done[-1]["state"], "submitted_at": done[-1]["submittedAt"]}
                            if done else None),
            "last_push_at": last_push_at(pr),
            "note": t.override.note if t.override else "",
            "needs_team_approval": (missing_team_approvals(pr, teams)
                                    if status[t.ref] == WAITING_ON_CI else []),
            "tags": tags,
        })
    prs.sort(key=lambda p: (p["requested_at"], p["repo"], p["number"]))

    dims = [
        {"id": "status", "name": "Status",
         "groups": [{"id": k, "name": v} for k, v in STATUSES]},
        {"id": "repo", "name": "Repo",
         "groups": [{"id": s, "name": s} for s in settings.repos.values()]},
    ]
    for dim in dimensions:
        dims.append({
            "id": dim["id"], "name": dim["name"],
            "groups": [{"id": g["id"], "name": g["name"]} for g in dim.get("groups") or []]
                      + [{"id": OTHER, "name": "Other"}],
        })
    return {
        "generated_at": generated_at,
        "reviewer": settings.reviewer,
        "mailbox_repo": settings.mailbox_repo,
        "repos": list(settings.repo_names.values()),
        "dimensions": dims,
        "prs": prs,
    }


def compute_statuses(tracked: list[Tracked], reviewer: str,
                     teams: list[RequiredTeam] = ()) -> dict[PRRef, str]:
    return {t.ref: compute_status(t.pr, reviewer, teams) for t in tracked}
