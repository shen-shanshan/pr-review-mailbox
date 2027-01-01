"""Parsing of PR references and of review request issue bodies."""

from __future__ import annotations

import re
from typing import NamedTuple


class PRRef(NamedTuple):
    repo: str  # "owner/name"
    number: int

    def __str__(self) -> str:
        return f"{self.repo}#{self.number}"

    @property
    def url(self) -> str:
        return f"https://github.com/{self.repo}/pull/{self.number}"

    @classmethod
    def parse(cls, text: str) -> "PRRef":
        refs = find_refs(text)
        if len(refs) != 1:
            raise ValueError(f"not a single PR reference: {text!r}")
        return refs[0]


_NAME = r"[A-Za-z0-9_.-]+"
_REF_RE = re.compile(
    rf"(?:https?://github\.com/(?P<u_repo>{_NAME}/{_NAME})/pull/(?P<u_num>\d+))"
    rf"|(?:(?<![\w/.-])(?P<s_repo>{_NAME}/{_NAME})#(?P<s_num>\d+))"
)

# Issue forms render each field as "### <label>\n\n<value>".
_SECTION_RE = re.compile(r"^###\s+(.+?)\s*$", re.MULTILINE)

PRS_HEADING = "Pull requests"
NOTES_HEADING = "Notes"


def find_refs(text: str) -> list[PRRef]:
    """Return the PR references in `text`, in order, without duplicates.

    Repository names are matched case-insensitively later; here they are
    kept as written.
    """
    seen: set[tuple[str, int]] = set()
    refs: list[PRRef] = []
    for m in _REF_RE.finditer(text or ""):
        repo = m.group("u_repo") or m.group("s_repo")
        number = int(m.group("u_num") or m.group("s_num"))
        key = (repo.lower(), number)
        if key not in seen:
            seen.add(key)
            refs.append(PRRef(repo, number))
    return refs


def find_tokens(text: str) -> list[str]:
    """Non-empty lines of the PR field, used to report unparseable lines."""
    return [line.strip() for line in (text or "").splitlines() if line.strip()]


def split_sections(body: str) -> dict[str, str]:
    """Split an issue-form body into {heading: value}."""
    body = body or ""
    matches = list(_SECTION_RE.finditer(body))
    sections: dict[str, str] = {}
    for i, m in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(body)
        value = body[m.end():end].strip()
        if value == "_No response_":
            value = ""
        sections[m.group(1).strip()] = value
    return sections


def parse_request_body(body: str) -> tuple[str, str]:
    """Return (prs_text, notes) of a request issue.

    Issues not created from the form (no "### Pull requests" heading) are
    parsed as a whole, with no notes.
    """
    sections = split_sections(body)
    if PRS_HEADING in sections:
        return sections[PRS_HEADING], sections.get(NOTES_HEADING, "")
    return body or "", ""


def unparsed_lines(prs_text: str) -> list[str]:
    """Lines of the PR field that contain no PR reference."""
    return [line for line in find_tokens(prs_text) if not find_refs(line)]
