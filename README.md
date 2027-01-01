# pr-review-mailbox

English | [简体中文](README.zh-CN.md)

A public review queue and mailbox for [@shen-shanshan](https://github.com/shen-shanshan): a GitHub Pages site that shows which pull requests in [vllm-project/vllm](https://github.com/vllm-project/vllm) and [Inferact/amd-kernels](https://github.com/Inferact/amd-kernels) are waiting for review, and a one-click way to ask for a review.

**Page:** https://shen-shanshan.github.io/pr-review-mailbox/

## Request a review

1. Click **Request a review** on the page (or [open the form directly](https://github.com/shen-shanshan/pr-review-mailbox/issues/new?template=review-request.yml)).
2. List the PRs, one per line, as links or `owner/repo#number`, and optionally add notes.
3. Submit. Within a few minutes a bot replies with each PR's position in the queue, and the PRs appear on the page.
4. You are mentioned in the issue whenever a review is submitted on one of the PRs.
5. The issue closes by itself once all its PRs are merged or closed.

Requests from the project's VIPs (listed in `config/settings.yaml`) always go to the front of the queue; the bot reply says so and the page shows a **VIP** badge next to the requester.

Only open PRs in the two repositories above are accepted. A PR that is already in the queue is linked to its earlier request, and an issue with nothing to queue is closed with the reason.

## What the page shows

The page lists PRs requested through this mailbox and PRs that were already reviewed. PRs that GitHub requests automatically through CODEOWNERS are not listed.

| Status | Meaning |
|---|---|
| Queued (gray) | Not reviewed yet, in request order |
| Waiting on Author (red) | Reviewed; waiting for the author to respond |
| Needs Re-Review (yellow) | The author asked for review again, or (if not approved) pushed new commits after the review; merging `main` does not count |
| Approved (green) | Approved; stays approved after new commits unless review is requested again |
| Waiting on CI Maintainers (blue) | Approved, but the PR changes CI files (`.buildkite`, `docker`, `requirements`, ... as listed in vllm's ruleset) and still needs an approval from `vllm-ci-maintainers` before it can be merged |
| Merged (purple) | Every merged PR in vllm and amd-kernels that was reviewed (any submitted review), all time |

- Stat cards at the top count each status; click one to show only that status.
- Merged PRs are listed in the Status view (50 at a time, with a **Show more** button). Other groupings show open PRs only, unless the Merged card is selected.
- **Group by** Status, Repo, Model, Feature or Type. PRs are tagged automatically from their title tags, labels and changed files. A PR can have several tags, but it is listed only once per view, under the first matching group in the order of `config/categories.yaml` (specific groups first, e.g. ROCm is the last Feature group).
- Click any tag to filter by it; use the search box for title, number, author or requester. The current view is kept in the URL, so it can be shared.
- **↻ Reload** (next to "Updated … ago") loads the latest synced data without reloading the page or losing the current view. It does not start a sync.
- **Run sync** in the footer is for the owner: it opens the workflow page, where **Run workflow** starts a sync right away.
- The page opens in dark mode; switch between light and dark themes with the button in the top-right corner (the choice is remembered).
- The site icon (browser tab and header) is the reviewer's GitHub avatar, shown as a circle; the browser-tab icon has a thin light blue border.

## How it works

A GitHub Actions workflow ([`update.yml`](.github/workflows/update.yml)) runs every hour, on every new or edited request issue (issues without the `review-request` label are ignored), and on every push to `master`. It:

1. reads open request issues and searches PRs already reviewed,
2. fetches the PRs, works out their status and tags,
3. replies to, labels and closes request issues as needed,
4. writes `data.json` and deploys the static page to GitHub Pages, with the CSS / JS links versioned by commit so browsers never mix cached old files with a new page.

Merged PRs from before a cutoff date are kept in [`data/merged_archive.json`](data/merged_archive.json), so each run only fetches PRs merged since then (a sync takes about 10 s). On the 1st of every month the workflow moves the cutoff to that day and commits the archive; you can also do it by hand with **Run workflow → roll_archive**. Everything else is recomputed on each run, and the state of request issues is kept in hidden markers in the bot's comments. See [docs/DESIGN.md](docs/DESIGN.md) for the full design.

## Configuration (for the owner)

All configuration is in `config/` on `master`; a push goes live within minutes.

| File | Purpose |
|---|---|
| [`config/settings.yaml`](config/settings.yaml) | Reviewer login, allowed repositories, teams required by rulesets (`required_teams`; keep the `vllm-ci-maintainers` member list up to date), VIP requesters (`vips`) |
| [`config/categories.yaml`](config/categories.yaml) | Rules for the Model, Feature and Type groups (title tags, title regex, labels, changed-file paths, repositories) |
| [`config/overrides.yaml`](config/overrides.yaml) | Manual adjustments for single PRs: `add` (track without a request), `hide`, `note`, `groups` |

Example `config/overrides.yaml`:

```yaml
prs:
  - pr: vllm-project/vllm#12345
    add: true
    note: "Blocks the next release"
    groups:
      feature: [rocm]
  - pr: vllm-project/vllm#23456
    hide: true
```

## Local development

```bash
pip install -r requirements.txt
python -m unittest discover -s tests              # unit tests
python scripts/sync.py --dry-run                  # real data, no writes to GitHub
python scripts/sync.py --dry-run --roll-archive   # also rebuild data/merged_archive.json
python scripts/favicon.py                         # round favicon from the avatar
python -m http.server -d site 8000                # preview at http://localhost:8000
```

`sync.py` reads with `MAILBOX_TOKEN` and writes with `GITHUB_TOKEN`; each falls back to the other, then to your `gh` login. With `--dry-run` it only prints the comments, labels and closes it would make.

## Deployment

1. Make the repository public.
2. Settings → Pages → Source: **GitHub Actions**.
3. Create a [fine-grained personal access token](https://github.com/settings/personal-access-tokens/new) with **Repository access: Public repositories** and no extra permissions, and save it as the repository secret `MAILBOX_TOKEN` (Settings → Secrets and variables → Actions, or `gh secret set MAILBOX_TOKEN`).
4. Push to `master` (or run the workflow by hand); the first run creates the labels and deploys the page.

`MAILBOX_TOKEN` is used only for reading (search and PR details): the built-in `GITHUB_TOKEN` cannot search other repositories. Replies, labels and closing issues use the built-in `GITHUB_TOKEN`, so they come from `github-actions[bot]`.

## Contributing

Read [AGENTS.md](AGENTS.md) first. Every design change or new feature must update [docs/DESIGN.md](docs/DESIGN.md) and both READMEs (this file and [README.zh-CN.md](README.zh-CN.md)).

## License

[GPL-3.0](LICENSE). The page font is [LXGW Yozai](https://github.com/lxgw/yozai-font) (SIL OFL 1.1, see [site/fonts/OFL.txt](site/fonts/OFL.txt)), self-hosted as a Latin subset built by `scripts/build_fonts.py`.
