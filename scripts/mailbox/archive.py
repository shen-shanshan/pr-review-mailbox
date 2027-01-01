"""Archive of merged PRs (docs/DESIGN.md §4.1).

Merged PRs hardly change, so the ones merged before `cutoff` are kept in
data/merged_archive.json and not fetched again; each sync only searches PRs
merged on or after the cutoff. Once a month the workflow rolls the cutoff
forward to the current day and commits the archive.

Entries keep the raw GraphQL fields that tagging and data.json need, so a
change of config/categories.yaml re-tags archived PRs too.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from .config import ROOT
from .refs import PRRef
from .status import reviews

ARCHIVE_PATH = ROOT / "data" / "merged_archive.json"

# PR fields kept per entry: what classify() and build_data() read for a
# merged PR. Timeline fields (commits, pushes, requests, latestReviews) only
# matter for open PRs.
KEEP = ("number", "title", "url", "state", "isDraft", "merged", "createdAt", "closedAt",
        "author", "repository", "labels", "files", "reviews")


@dataclass
class Archive:
    cutoff: str | None = None  # "YYYY-MM-DD"; PRs merged before it are archived
    prs: dict[PRRef, dict] = field(default_factory=dict)


def archivable(pr: dict | None) -> bool:
    """Merged and reviewed (a submitted review by the reviewer)."""
    return bool(pr and pr.get("merged") and reviews(pr))


def slim(pr: dict) -> dict:
    out = {k: pr[k] for k in KEEP if k in pr}
    files = out.get("files") or {}
    out["files"] = {"nodes": files.get("nodes") or []}
    return out


def load(path: Path = ARCHIVE_PATH) -> Archive:
    if not path.exists():
        return Archive()
    raw = json.loads(path.read_text(encoding="utf-8"))
    prs = {PRRef(p["repository"]["nameWithOwner"], p["number"]): p for p in raw["prs"]}
    return Archive(raw.get("cutoff"), prs)


def save(archive: Archive, path: Path = ARCHIVE_PATH) -> None:
    entries = [archive.prs[r] for r in sorted(archive.prs, key=lambda r: (r.repo, r.number))]
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps({"cutoff": archive.cutoff, "count": len(entries), "prs": entries},
                      indent=1, ensure_ascii=False)
    path.write_text(text + "\n", encoding="utf-8")


def roll(archive: Archive, fetched: dict[PRRef, dict | None], new_cutoff: str) -> Archive:
    """A new archive with cutoff `new_cutoff`: the old entries plus every
    fetched PR that is archivable and was merged before the new cutoff."""
    prs = dict(archive.prs)
    for ref, pr in fetched.items():
        if archivable(pr) and (pr.get("closedAt") or "")[:10] < new_cutoff:
            prs[ref] = slim(pr)
    return Archive(new_cutoff, prs)
