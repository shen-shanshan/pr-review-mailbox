"""Loading of config/*.yaml."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .refs import PRRef

ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = ROOT / "config"


@dataclass
class Settings:
    reviewer: str
    mailbox_repo: str
    site_url: str
    repos: dict[str, str]  # lower-case "owner/name" -> short name
    repo_names: dict[str, str]  # lower-case "owner/name" -> canonical name
    request_label: str
    required_teams: list[dict] = field(default_factory=list)
    vips: set[str] = field(default_factory=set)  # lower-case logins

    def is_vip(self, login: str) -> bool:
        return (login or "").lower() in self.vips

    def canonical_repo(self, repo: str) -> str | None:
        return self.repo_names.get(repo.lower())

    def short(self, repo: str) -> str:
        return self.repos[repo.lower()]


@dataclass
class Override:
    ref: PRRef
    add: bool = False
    hide: bool = False
    added_at: str | None = None
    note: str = ""
    groups: dict[str, list[str]] = field(default_factory=dict)


def _load(name: str, config_dir: Path) -> dict:
    with open(config_dir / name, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def load_settings(config_dir: Path = CONFIG_DIR) -> Settings:
    raw = _load("settings.yaml", config_dir)
    repos = {r["name"].lower(): r["short"] for r in raw["repos"]}
    names = {r["name"].lower(): r["name"] for r in raw["repos"]}
    return Settings(
        reviewer=raw["reviewer"],
        mailbox_repo=raw["mailbox_repo"],
        site_url=raw["site_url"],
        repos=repos,
        repo_names=names,
        request_label=raw.get("request_label", "review-request"),
        required_teams=raw.get("required_teams") or [],
        vips={v.lower() for v in raw.get("vips") or []},
    )


def load_categories(config_dir: Path = CONFIG_DIR) -> list[dict]:
    return _load("categories.yaml", config_dir).get("dimensions", [])


def load_overrides(
    settings: Settings, config_dir: Path = CONFIG_DIR
) -> dict[PRRef, Override]:
    result: dict[PRRef, Override] = {}
    for item in _load("overrides.yaml", config_dir).get("prs") or []:
        ref = PRRef.parse(item["pr"])
        repo = settings.canonical_repo(ref.repo)
        if repo is None:
            raise ValueError(f"overrides.yaml: {ref} is not in an allowed repo")
        ref = PRRef(repo, ref.number)
        added_at = item.get("added_at")
        if isinstance(added_at, (dt.date, dt.datetime)):
            added_at = added_at.isoformat()
        if added_at and len(added_at) == 10:
            added_at += "T00:00:00Z"
        result[ref] = Override(
            ref=ref,
            add=bool(item.get("add")),
            hide=bool(item.get("hide")),
            added_at=added_at,
            note=item.get("note") or "",
            groups={k: list(v) for k, v in (item.get("groups") or {}).items()},
        )
    return result
