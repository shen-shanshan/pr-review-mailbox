"""Team approvals that a repository ruleset requires for some paths
(docs/DESIGN.md §6, "Waiting on CI Maintainers")."""

from __future__ import annotations

import fnmatch
from dataclasses import dataclass

from .github import GitHub, GitHubError


@dataclass
class RequiredTeam:
    repo: str
    team: str
    patterns: list[str]
    members: set[str]  # lower-case logins


def load_required_teams(gh: GitHub, configs: list[dict]) -> list[RequiredTeam]:
    """Resolve `required_teams` from settings.yaml.

    File patterns come from the repo's rulesets (readable without auth);
    members come from the team API if the token can read it, else from the
    config. A team whose patterns cannot be read is skipped with a warning.
    """
    teams = []
    for cfg in configs:
        repo, team_id = cfg["repo"], int(cfg["team_id"])
        try:
            patterns = ruleset_patterns(gh, repo, team_id)
        except GitHubError as e:
            print(f"::warning::cannot read rulesets of {repo}: {e}")
            continue
        if not patterns:
            print(f"::warning::no required_reviewers entry for team {team_id} in {repo} rulesets")
            continue
        members = list(cfg.get("members") or [])
        org = repo.split("/")[0]
        try:
            live = gh.get_all(f"/orgs/{org}/teams/{cfg['team']}/members")
            members = [m["login"] for m in live]
        except GitHubError:
            pass  # team membership is not public; keep the configured list
        teams.append(RequiredTeam(repo, cfg["team"], patterns, {m.lower() for m in members}))
    return teams


def ruleset_patterns(gh: GitHub, repo: str, team_id: int) -> list[str]:
    patterns: list[str] = []
    for summary in gh.get(f"/repos/{repo}/rulesets"):
        ruleset = gh.get(f"/repos/{repo}/rulesets/{summary['id']}")
        if ruleset.get("enforcement") != "active":
            continue
        for rule in ruleset.get("rules") or []:
            if rule.get("type") != "pull_request":
                continue
            for req in (rule.get("parameters") or {}).get("required_reviewers") or []:
                reviewer = req.get("reviewer") or {}
                if reviewer.get("type") == "Team" and reviewer.get("id") == team_id:
                    patterns += [p for p in req.get("file_patterns") or [] if p not in patterns]
    return patterns


def matched_paths(pr: dict, patterns: list[str]) -> list[str]:
    """Changed files of the PR that match any pattern."""
    files = [n["path"] for n in (pr.get("files") or {}).get("nodes") or []]
    return [f for f in files if any(fnmatch.fnmatch(f, p) for p in patterns)]


def missing_team_approvals(pr: dict, teams: list[RequiredTeam]) -> list[dict]:
    """Required teams of this PR that have no approval yet.

    Returns [{"team": name, "paths": [top-level dirs or files]}].
    """
    repo = (pr.get("repository") or {}).get("nameWithOwner", "").lower()
    approvers = {
        ((n.get("author") or {}).get("login") or "").lower()
        for n in (pr.get("latestReviews") or {}).get("nodes") or []
        if n.get("state") == "APPROVED"
    }
    missing = []
    for team in teams:
        if team.repo.lower() != repo:
            continue
        files = matched_paths(pr, team.patterns)
        if files and not approvers & team.members:
            areas = list(dict.fromkeys(f.split("/")[0] if "/" in f else f for f in files))
            missing.append({"team": team.team, "paths": areas})
    return missing
