#!/usr/bin/env python3
"""Collect tracked PRs, handle review request issues, write site/data.json.

Run by .github/workflows/update.yml. Locally:

    python scripts/sync.py --dry-run                  # read-only, prints planned writes
    python scripts/sync.py --dry-run --roll-archive   # also roll data/merged_archive.json
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from mailbox import archive as merged_archive  # noqa: E402
from mailbox.build import Tracked, build_data, compute_statuses, queue_positions  # noqa: E402
from mailbox.config import ROOT, load_categories, load_overrides, load_settings  # noqa: E402
from mailbox.github import GitHub  # noqa: E402
from mailbox.intake import RequestIssue, decide, owned_refs  # noqa: E402
from mailbox.refs import PRRef  # noqa: E402
from mailbox.required import load_required_teams  # noqa: E402
from mailbox.status import reviews  # noqa: E402

FIRST_YEAR = 2023  # vllm-project/vllm was created in 2023

def search_merged(gh: GitHub, query: str, this_year: int) -> list[PRRef]:
    """All results of a merged-PR search. The search API returns at most
    1000 results, so larger result sets are split by merge year."""
    if gh.search_count(query) <= 1000:
        return gh.search_prs(query)
    refs: list[PRRef] = []
    for year in range(FIRST_YEAR, this_year + 1):
        refs += gh.search_prs(f"{query} merged:{year}-01-01..{year}-12-31")
    return refs


def iso(t: dt.datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dry-run", action="store_true",
                    help="do not write to GitHub; print the planned writes")
    ap.add_argument("--out", default=str(ROOT / "site" / "data.json"))
    ap.add_argument("--archive", default=str(merged_archive.ARCHIVE_PATH),
                    help="archive of merged PRs (docs/DESIGN.md §4.1)")
    ap.add_argument("--roll-archive", action="store_true",
                    help="search all merged PRs and move the archive cutoff to today")
    args = ap.parse_args()

    settings = load_settings()
    dimensions = load_categories()
    overrides = load_overrides(settings)
    gh = GitHub(dry_run=args.dry_run)
    if os.environ.get("GITHUB_ACTIONS") and not os.environ.get("MAILBOX_TOKEN"):
        print("::warning::MAILBOX_TOKEN is not set; the Actions GITHUB_TOKEN cannot "
              "search other repositories, so reviewed PRs will be missing. "
              "See README, Deployment.")
    box = settings.mailbox_repo
    now = dt.datetime.now(dt.timezone.utc)

    gh.ensure_label(box, settings.request_label, "0e8a16", "A request to review pull requests")
    for repo in settings.repo_names.values():
        gh.ensure_label(box, f"repo:{settings.short(repo)}", "1d76db", f"Requests for {repo}")

    # 1. Request issues: open ones, and completed ones (their requesters are
    #    still shown on merged PRs).
    def load_issues(state: str, since: str | None = None) -> list[RequestIssue]:
        out = []
        for raw in gh.issues(box, settings.request_label, state, since):
            comments = gh.comments(box, raw["number"]) if raw.get("comments") else []
            out.append(RequestIssue.from_api(raw, comments, settings))
        return out

    open_issues = load_issues("open")
    done_issues = [i for i in load_issues("closed") if i.state_reason == "completed"]

    # 2. PRs the reviewer reviewed: open ones, and every merged one. Merged
    #    PRs before the archive cutoff come from the archive; a roll searches
    #    all of them again to pick up reviews made after a PR was merged.
    archive = merged_archive.load(Path(args.archive))
    repo_q = " ".join(f"repo:{r}" for r in settings.repo_names.values())
    base_q = f"is:pr reviewed-by:{settings.reviewer} -author:{settings.reviewer} {repo_q}"
    reviewed_open = gh.search_prs(f"{base_q} is:open")
    merged_q = f"{base_q} is:merged"
    if archive.cutoff and not args.roll_archive:
        merged_q += f" merged:>={archive.cutoff}"
    reviewed_merged = search_merged(gh, merged_q, now.year)

    # 3. Fetch every PR that may be tracked and is not archived.
    wanted = [r for i in open_issues + done_issues for r in i.refs
              if settings.canonical_repo(r.repo)]
    wanted += reviewed_open + reviewed_merged
    wanted += [ref for ref, o in overrides.items() if o.add]
    fetched = gh.fetch_prs([r for r in wanted if r not in archive.prs], settings.reviewer)
    prs: dict[PRRef, dict | None] = {**archive.prs, **fetched}

    # 4. Tracked set.
    owner = owned_refs(open_issues, prs, settings)
    tracked: dict[PRRef, Tracked] = {}

    def track(ref: PRRef, source: str) -> Tracked | None:
        pr = prs.get(ref)
        if pr is None:
            return None
        if ref not in tracked:
            tracked[ref] = Tracked(ref, pr, override=overrides.get(ref))
        tracked[ref].sources.add(source)
        return tracked[ref]

    by_number = {i.number: i for i in open_issues}
    for ref, number in owner.items():
        if (t := track(ref, "request")):
            t.requests.append(by_number[number])
    for issue in done_issues:
        for ref in issue.refs:
            if issue.acked(ref) and (t := track(ref, "request")):
                t.requests.append(issue)
    for ref in [*reviewed_open, *reviewed_merged, *archive.prs]:
        track(ref, "reviewed")
    for ref, o in overrides.items():
        if o.add:
            track(ref, "manual")

    def visible(t: Tracked) -> bool:
        if t.override and t.override.hide:
            return False
        if t.pr["state"] != "OPEN":
            # Finished PRs are listed only if merged and reviewed (Merged).
            return bool(t.pr.get("merged")) and bool(reviews(t.pr))
        return True

    items = [t for t in tracked.values() if visible(t)]
    teams = load_required_teams(gh, settings.required_teams)
    status = compute_statuses(items, settings.reviewer, teams)
    positions = queue_positions(items, status, settings)
    queue_len = len(positions)

    # 5. Handle open request issues.
    for issue in open_issues:
        d = decide(issue, owner, prs, status, positions, queue_len, settings)
        if d.body:
            gh.comment(box, issue.number, d.body)
        if d.labels:
            gh.add_labels(box, issue.number, d.labels)
        if d.close_reason:
            gh.close_issue(box, issue.number, d.close_reason)

    # 6. data.json.
    data = build_data(items, status, dimensions, settings, iso(now), teams)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")

    if args.roll_archive:
        rolled = merged_archive.roll(archive, fetched, now.strftime("%Y-%m-%d"))
        merged_archive.save(rolled, Path(args.archive))
        print(f"rolled {args.archive}: cutoff {archive.cutoff} -> {rolled.cutoff}, "
              f"{len(archive.prs)} -> {len(rolled.prs)} PRs")

    counts: dict[str, int] = {}
    for p in data["prs"]:
        counts[p["status"]] = counts.get(p["status"], 0) + 1
    print(f"wrote {out}: {len(data['prs'])} PRs {counts}; "
          f"{len(open_issues)} open requests; {len(fetched)} PRs fetched, "
          f"{len(archive.prs)} from archive (cutoff {archive.cutoff}); "
          f"{len(gh.writes)} GitHub writes"
          + (" (dry run)" if args.dry_run else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
