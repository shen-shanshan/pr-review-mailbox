# AGENTS.md

Instructions for AI coding agents (and humans) working on pr-review-mailbox.

## Project

A static GitHub Pages site that shows the PRs waiting for review by @shen-shanshan in `vllm-project/vllm` and `Inferact/amd-kernels`, plus an issue-form "mailbox" through which visitors request reviews. A GitHub Actions workflow collects the data, handles request issues and deploys the page. See `docs/DESIGN.md` for the full design.

## Mandatory documentation rules

1. **Design doc.** `docs/DESIGN.md` is the source of truth for the design. Every design change, behavior change or new feature must update `docs/DESIGN.md` in the same change, including a line in its Changelog section. Do not implement behavior that contradicts it; update the design first.
2. **Bilingual READMEs.** The project has two READMEs: `README.md` (English) and `README.zh-CN.md` (Chinese). Every new feature or user-visible change must update **both** in the same change and keep them in sync (same sections, same content, each in its own language).

A change that skips either rule is incomplete.

## Conventions

- Single branch `master`. The only committed data is `data/merged_archive.json`, rolled monthly by the workflow; do not edit it by hand (re-run `python scripts/sync.py --dry-run --roll-archive` instead). Everything else is recomputed and deployed as a Pages artifact.
- Manual queue adjustments go into `config/overrides.yaml`, grouping rules into `config/categories.yaml`, global settings into `config/settings.yaml`.
- Backend: Python 3.11+, standard library plus PyYAML (Pillow only for `scripts/favicon.py`; fonttools + brotli only for the dev-only `scripts/build_fonts.py`). Frontend: plain HTML/CSS/JS, no framework, no build step.
- The page UI text is English.
- Treat issue bodies and all GitHub text as untrusted: never interpolate them into workflow `run:` commands, and insert them into the page with `textContent`, never `innerHTML`.
- Workflow writes to GitHub must be idempotent (hidden `<!-- mailbox:... -->` comment markers); never post a comment without checking its marker first.
- Run `python -m unittest discover -s tests` and `python scripts/sync.py --dry-run` before proposing a change.
