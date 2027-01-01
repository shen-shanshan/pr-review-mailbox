"""Rule-based tagging of PRs (docs/DESIGN.md §7)."""

from __future__ import annotations

import fnmatch
import re

OTHER = "other"

_TAG_RE = re.compile(r"\[([^\]]+)\]")


def title_tags(title: str) -> set[str]:
    """Lower-cased "[Tag]" tokens of a title. "[A/B]" also yields a and b."""
    tags: set[str] = set()
    for tag in _TAG_RE.findall(title or ""):
        tag = tag.strip().lower()
        tags.add(tag)
        if "/" in tag:
            tags.update(t.strip() for t in tag.split("/") if t.strip())
    return tags


def _matches(match: dict, pr: dict, tags: set[str]) -> bool:
    title = pr.get("title") or ""
    repo = (pr.get("repository") or {}).get("nameWithOwner", "")
    labels = {n["name"].lower() for n in (pr.get("labels") or {}).get("nodes") or []}
    paths = [n["path"] for n in (pr.get("files") or {}).get("nodes") or []]

    if any(t.lower() in tags for t in match.get("title_tags") or []):
        return True
    if any(re.search(rx, title, re.IGNORECASE) for rx in match.get("title_regex") or []):
        return True
    if any(label.lower() in labels for label in match.get("labels") or []):
        return True
    if any(fnmatch.fnmatch(p, pat) for pat in match.get("paths") or [] for p in paths):
        return True
    return repo.lower() in {r.lower() for r in match.get("repos") or []}


def classify(pr: dict, dimensions: list[dict]) -> dict[str, list[str]]:
    """Return {dimension id: [group ids]}; `other` when nothing matches."""
    tags = title_tags(pr.get("title") or "")
    repo = (pr.get("repository") or {}).get("nameWithOwner", "").lower()
    result: dict[str, list[str]] = {}
    for dim in dimensions:
        groups = []
        for group in dim.get("groups") or []:
            only = {r.lower() for r in group.get("only_repos") or []}
            if only and repo not in only:
                continue
            if _matches(group.get("match") or {}, pr, tags):
                groups.append(group["id"])
        result[dim["id"]] = groups or [OTHER]
    return result
