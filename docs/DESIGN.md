# pr-review-mailbox Design

Status: v0.26 (2027-01-01), deployed.

This document is the single source of truth for the design of this project. Every design change or new feature must update it in the same change (see `AGENTS.md`).

## 1. Goals

pr-review-mailbox is a public GitHub Pages site that shows the pull requests waiting for review by [@shen-shanshan](https://github.com/shen-shanshan) (the *reviewer*), and a "mailbox" through which anyone can ask the reviewer to review a PR.

1. Show the review queue: how many PRs are waiting, for how long, and in which state.
2. Let visitors request a review with one click (a GitHub issue form), with no manual work by the reviewer to collect the requests.
3. Group PRs automatically by status, repository, model, feature and type; let visitors filter by these tags.
4. Light / dark theme switch in the top-right corner.

Non-goals (v1):

- No backend server, no database, no third-party form service.
- No history or trend charts (only the merged-PR archive is persisted; see §4).
- The page UI is English only (READMEs are bilingual).
- PRs that GitHub auto-requests from the reviewer via CODEOWNERS are **not** shown (about 275 in vllm; too noisy). Only explicit requests through this project and PRs the reviewer already reviewed are tracked.

## 2. Scope of tracked PRs

Allowed repositories (configurable in `config/settings.yaml`):

- `vllm-project/vllm`
- `Inferact/amd-kernels`

A PR is *tracked* if it is in an allowed repository, is not authored by the reviewer, and at least one of these holds:

| Source | How it is found |
|---|---|
| Visitor request | Linked from an open issue labeled `review-request` in this repository |
| Already reviewed | GitHub search `is:pr reviewed-by:<reviewer> repo:<allowed repo>` |
| Manual add | `add: true` entry in `config/overrides.yaml` |

A tracked PR is removed from the page if it has `hide: true` in `config/overrides.yaml`.

Open tracked PRs are shown in the queue. Every merged PR in the allowed repositories that the reviewer has reviewed (any submitted review: approve, changes requested or comment), over all time, is shown in a collapsed "Merged" section. Merged PRs the reviewer never reviewed, and PRs closed without merge, are not shown.

## 3. Architecture

```mermaid
flowchart LR
  V[Visitor] -->|"Request Review" button| F[Issue form<br/>review-request.yml]
  F --> I[Issue in this repo<br/>label: review-request]
  I -->|issues: opened/edited/reopened| W
  C[cron hourly] --> W
  P[push to master] --> W
  D[workflow_dispatch] --> W
  subgraph W[GitHub Actions: update.yml]
    S1[sync.py<br/>collect + intake + lifecycle] --> S2[build data.json]
    S2 --> S3[upload Pages artifact<br/>site/ + data.json]
  end
  GH[(GitHub API<br/>GraphQL + REST)] <--> S1
  S3 --> PG[GitHub Pages<br/>index.html + app.js]
  PG -->|fetch data.json| PG
  V --> PG
  R[Reviewer] -->|edit config/*.yaml| P
```

- Only one branch, `master`. It holds the code, the config and the manual overrides.
- The only committed data is the merged-PR archive `data/merged_archive.json` (§4.1), rewritten by the workflow once a month. Everything else is recomputed on each run from the GitHub API, the archive and state stored on the issues themselves (labels and hidden comment markers); the site is deployed as a Pages artifact (`actions/upload-pages-artifact` + `actions/deploy-pages`).
- Any push to `master` triggers a run, so code and config changes go live within minutes. The reviewer never edits generated data by hand; manual adjustments go into `config/overrides.yaml`.
- Two tokens. **Reads** (search, PR details, request issues) use `MAILBOX_TOKEN`, a fine-grained personal access token of the reviewer with read-only access to public repositories, stored as a repository secret. It is required: the workflow's `GITHUB_TOKEN` is a GitHub App token whose search API only covers this repository, so `reviewed-by:` searches in vllm / amd-kernels return nothing (seen on the first deployment, 2027-01-01). **Writes** (issue comments, labels, closing) use `GITHUB_TOKEN` (`issues: write`), so bot replies come from `github-actions[bot]`. Each falls back to the other, and locally to `gh auth token`. Without `MAILBOX_TOKEN` in Actions the run prints a warning.
- Workflow permissions: `contents: write` (only to commit the rolled archive), `issues: write`, `pages: write`, `id-token: write`.
- Each run also makes sure the labels `review-request`, `repo:vllm` and `repo:amd-kernels` exist.
- Runs are serialized with a `concurrency` group on the `sync` job, so two runs never comment on the same issue at once.
- Issue events trigger a run only for issues labeled `review-request` (job condition `contains(github.event.issue.labels.*.name, 'review-request')`); any other issue, which anyone can open, is skipped. The issue form adds the label at creation, so the `opened` event already carries it. The concurrency group is on the job, not the workflow, so a skipped run never enters the group and cannot replace a pending run. The label is written in the workflow and must match `request_label` in `config/settings.yaml`.
- Who can trigger: schedule (GitHub); `push` and `workflow_dispatch` need write access (only the reviewer); issue events from anyone, limited as above. Pull requests from forks do not run this workflow.

### 3.1 Repository layout

```
.github/
  ISSUE_TEMPLATE/review-request.yml   # issue form
  ISSUE_TEMPLATE/config.yml           # keeps blank issues enabled, adds a link to the page
  workflows/update.yml                # sync + build + deploy
  workflows/test.yml                  # unit tests on push / PR
config/
  settings.yaml                       # reviewer login, allowed repos, required teams, etc.
  categories.yaml                     # grouping rules (model / feature / type)
  overrides.yaml                      # manual add / hide / note / groups
scripts/
  sync.py                             # entry point, called by the workflow
  favicon.py                          # round favicon from the reviewer's avatar
  build_fonts.py                      # dev-only: Latin WOFF2 subset of LXGW Yozai
  mailbox/
    config.py                         # load config/*.yaml
    refs.py                           # PR refs and issue-form body parsing
    github.py                         # REST + GraphQL client (stdlib urllib), batched PR query
    status.py                         # review status (§6)
    required.py                       # ruleset team approvals (§6)
    classify.py                       # rule-based tags (§7)
    intake.py                         # request issue decisions (§5), pure functions
    build.py                          # tracked set -> data.json (§9.1)
    archive.py                        # merged-PR archive (§4.1)
data/
  merged_archive.json                 # merged PRs before the cutoff (§4.1), committed
site/
  index.html  app.js  styles.css      # static page, no build step
  fonts/                              # Yozai WOFF2 subsets + OFL.txt
tests/                                # unittest; helpers.py builds API-shaped objects
requirements.txt                      # PyYAML, Pillow
docs/DESIGN.md
AGENTS.md  README.md  README.zh-CN.md
```

Python 3.11+, standard library plus `PyYAML` and `Pillow` (favicon only). The frontend is plain HTML/CSS/JS with no framework and no build step.

## 4. State

All state except the merged-PR archive is derived each run:

| State | Stored in |
|---|---|
| Request queue | Open issues with label `review-request` and their bodies |
| Request time | Issue `created_at` |
| "Acknowledged PR X" | Bot comment on the issue containing `<!-- mailbox:ack:<owner>/<repo>#<n> -->` |
| "Notified requester of review R" | Bot comment containing `<!-- mailbox:reviewed:<owner>/<repo>#<n>:<review_id> -->` |
| "Reported PR X as duplicate" | `<!-- mailbox:dup:<owner>/<repo>#<n> -->` |
| "Rejected line L" | `<!-- mailbox:reject:<sha1(L)[:12]> -->` |
| "Closed as finished" | `<!-- mailbox:done:<issue> -->` |
| Merged | `data/merged_archive.json` for PRs merged before its cutoff, plus GitHub search `is:pr is:merged reviewed-by:<reviewer> -author:<reviewer> merged:>=<cutoff>` in the allowed repos; completed request issues only add their requesters to these PRs |
| Manual adjustments | `config/overrides.yaml` on `master` |

Because acknowledgements and notifications are keyed by hidden markers, every run is idempotent: a failed or repeated run never posts a duplicate comment.

Markers are trusted only in comments by a bot account or by an `OWNER` / `MEMBER` / `COLLABORATOR` of this repository, so a requester cannot suppress messages by pasting a marker into their own comment.

### 4.1 Merged-PR archive

Fetching every merged PR on each run made a sync take about 50 s (272 PRs fetched on 2027-01-01). Merged PRs hardly change, so `data/merged_archive.json` keeps those merged before a `cutoff` date (`scripts/mailbox/archive.py`):

- Format: `{"cutoff": "YYYY-MM-DD", "count": N, "prs": [...]}`, entries sorted by repo and number for small diffs. Each entry keeps the raw GraphQL fields needed for a merged PR (`number`, `title`, `url`, `state`, `isDraft`, `merged`, `createdAt`, `closedAt`, `author`, `repository`, `labels`, `files` (first 100), `reviews` of the reviewer), not computed tags, so changes to `config/categories.yaml` re-tag archived PRs too. Only merged PRs with a submitted review by the reviewer are archived.
- Normal run: search merged PRs with `merged:>=<cutoff>` only, fetch PRs that are not archived, and take archived PRs from the file. On 2027-01-01 this is 24 PRs fetched instead of 272 and about 9 s instead of 50 s, with an identical `data.json`.
- Roll (`sync.py --roll-archive`): search all merged PRs (no date limit), fetch the ones not in the archive, and write a new archive whose cutoff is the current UTC day, adding every fetched merged-and-reviewed PR merged before it. Existing entries are kept as they are.
- Schedule: the workflow rolls at `41 0 1 * *` (00:41 UTC on the 1st of each month), or when run by hand with the `roll_archive` input, and commits the file as `github-actions[bot]` (`git pull --rebase` before the push). The monthly commit also keeps the repository active, so GitHub does not disable the hourly schedule after 60 days without activity.
- Limitation: a PR merged before the cutoff that the reviewer reviews only after it was merged appears at the next roll.

## 5. Review request flow

### 5.1 Issue form (`review-request.yml`)

- Form name: `Request Review` (same as the page button); title prefix: `[Request Review] ` (renamed from "Request a review" / `[Review request] ` on 2027-01-01; only the form defaults changed, the label is still `review-request` and titles are not parsed).
- Labels added automatically: `review-request`
- Fields:
  - `prs` (textarea, required): one PR per line, as a URL (`https://github.com/vllm-project/vllm/pull/12345`) or a short ref (`vllm-project/vllm#12345`).
  - `notes` (textarea, optional): context, what to focus on.
- Each field has a `description` with instructions and a `placeholder` showing a filled-in example, so the form itself is the template:

```yaml
prs:
  placeholder: |
    https://github.com/vllm-project/vllm/pull/12345
    Inferact/amd-kernels#67
notes:
  placeholder: |
    What the PR does in one sentence, what you would like me to focus on
    (e.g. the ROCm path, the kernel numerics), and any deadline.
```

- A markdown block at the top of the form explains what happens next (auto reply with queue position, notification when reviewed, auto close when the PRs are merged or closed) and links to the page.

The page's "Request Review" button links to `https://github.com/shen-shanshan/pr-review-mailbox/issues/new?template=review-request.yml`.

### 5.2 Intake (each run, for every open `review-request` issue)

1. Parse all PR refs from the `Pull requests` section of the body (the issue body is untrusted text; it is read from the API inside Python, never interpolated into a shell command). An issue created without the form but labeled `review-request` is parsed as a whole. Repository names are matched case-insensitively and normalized to the configured spelling. Lines without any PR ref are rejected as unparseable.
2. Validate each ref: allowed repository, PR exists, PR is open, PR author is not the reviewer.
3. Each requested PR is *owned* by one open request issue in which it is valid or already acknowledged: the earliest VIP request (§6.1) if any, else the earliest request (by creation time). So a VIP re-requesting a PR that a non-VIP requested first takes it over; the earlier issue then reports the PR as "already requested in #<VIP issue>" and, if that was its only PR, is closed as a duplicate (the PR stays queued, now at the front). For each PR of this issue not yet acknowledged:
   - if this issue owns it, it is acknowledged;
   - otherwise it is a duplicate of the owning issue.
4. Post one comment per run per issue (only if something new happened), listing:
   - accepted PRs with their queue position ("#3 of 12 in the queue") and a link to the page; for a VIP requester also "@<login>, you are a VIP of this project, so your pull requests are placed at the front of the queue.",
   - duplicates with a link to the earlier issue,
   - rejected refs with the reason.
5. Labels: add `repo:vllm` / `repo:amd-kernels` for the repos involved.
6. Close the issue:
   - as `not_planned` with label `invalid` if it owns no PR and none is a duplicate,
   - as `duplicate` with label `duplicate` if it owns no PR and at least one is a duplicate.

Editing the issue re-runs intake; only PRs not yet acknowledged produce new comments.

### 5.3 Lifecycle (each run)

- **Reviewed:** when the reviewer submits a review on a requested PR after the issue was created, comment on the issue mentioning the requester: "Reviewed vllm-project/vllm#12345 (changes requested)". One comment per review (keyed by review id).
- **Finished:** when every PR of a request issue is merged or closed, comment a short summary and close the issue (reason `completed`).
- **Withdrawn:** if the requester closes the issue, its PRs stop being tracked unless another source still tracks them.
- All messages of one run for one issue (acknowledged, duplicate, rejected, reviewed, finished) are combined into a single comment.

## 6. Review status model

Computed per tracked PR from the reviewer's reviews and the PR timeline. The table is in display order (stat cards left to right, groups top to bottom); labels are title case as shown on the page.

| Status (id) | Color | Rule |
|---|---|---|
| Queued (`queued`) | gray | The reviewer has not reviewed the PR yet. |
| Waiting on Author (`waiting_on_author`) | red | The reviewer's latest review is `COMMENTED` or `CHANGES_REQUESTED` and nothing new happened since. |
| Needs Re-Review (`needs_rereview`) | yellow | The reviewer was re-requested after their latest review; or the PR is not approved and the author pushed a commit after the latest review. |
| Approved (`approved`) | green | The reviewer's latest non-comment review is `APPROVED` and the reviewer was not re-requested since. Pushes after the approval do not change it (decided 2027-01-01, to keep rebases and small follow-ups from reopening approved PRs). |
| Waiting on CI Maintainers (`waiting_on_ci`) | blue | Would be Approved, but the PR changes a file that a repository ruleset reserves for a team (vllm: `vllm-ci-maintainers` for `.buildkite/**`, `.github/workflows/**`, `docker/**`, `requirements/**`, ...) and no team member's latest review is `APPROVED`, so it cannot be merged yet. |
| Merged (`merged`) | purple | Merged, and the reviewer submitted at least one review on it (all time). `reviewed-by:` search also returns PRs where the reviewer only has an unsubmitted `PENDING` review draft; those are dropped. PRs closed without merge (`closed`) are not shown. |

Colors are GitHub's palette (light / dark): gray `#6e7781` / `#8b949e`, red `#cf222e` / `#f85149`, yellow `#bf8700` / `#d29922`, green `#1a7f37` / `#3fb950`, blue `#0969da` / `#4493f8`, purple `#8250df` / `#ab7df8`.

"Pushed after the review" is the latest of: the committer date of the last non-merge commit among the last 20 commits, and the time of a `HeadRefForcePushedEvent`. Merge commits (two or more parents, e.g. merging `main` into the PR branch) do not count, so keeping a branch up to date does not move a PR to Needs Re-Review. The committer date is used (not the author date) because a rebase updates it. `PENDING` (unsubmitted) reviews are ignored.

The search API returns at most 1000 results per query; when the merged search has more, `sync.py` splits it by merge year (`merged:YYYY-01-01..YYYY-12-31`, from 2023). About 250 merged PRs on 2027-01-01; `data.json` is about 250 KB and the archive about 300 KB. Merged PRs keep only their first 100 changed files (used for grouping); the REST fallback for larger file lists runs for open PRs only.

Team approvals (`scripts/mailbox/required.py`, configured as `required_teams` in `config/settings.yaml`):

- The file patterns are read on every run from the repository's active rulesets: every `pull_request` rule's `required_reviewers` entry whose reviewer is the configured `team_id`. Rulesets of public repositories are readable with any token, so the status follows rule changes in vllm automatically. If they cannot be read, the team is skipped with a warning (PRs then show `Approved`).
- Team membership is not public, so the members come from `members` in the config unless the token can list the team (`/orgs/<org>/teams/<slug>/members`). The list must be kept in sync by hand.
- Approvals of anyone are read from the PR's `latestReviews` (latest review per author). The PR's changed files come from GraphQL (first 100); for larger PRs the full list is fetched from the REST files API (up to 3000).
- The row shows "needs @<team> (<areas>)" where areas are the top-level directories (or root files) of the matching files.

Queue order (used for "#N in the queue" and for sorting inside a group): VIP requests first (§6.1), then request time, earliest first. Request time is the earliest request issue, or the manual add time (`added_at` in overrides, else the PR's creation time), or the reviewer's first review time for PRs found by search. There is no other priority.

### 6.1 VIP requesters

`vips` in `config/settings.yaml` lists GitHub logins (case-insensitive); initially `Fangzhou-Ai` and `whx-sjtu`, plus `shen-shanshan` (2027-01-01).

- A PR is VIP when one of its request issues was opened by a VIP. Only the requester counts: a PR written by a VIP but requested by someone else, or found only by the reviewed-by search, is not VIP.
- VIP PRs come first in the queue ("#1 of N") and in every group, ordered among themselves by request time.
- The acknowledgement comment tells the VIP requester that their PRs were placed at the front of the queue because they are a VIP of this project.
- The page shows a gold **VIP** badge after the requester in the row's meta line; `data.json` has `vip` on the PR and on each request.

## 7. Classification

Every PR gets tags in five dimensions. `Status` and `Repo` are computed; the other three come from rules in `config/categories.yaml`.

Initial groups:

| Dimension | Groups |
|---|---|
| Status | Queued, Waiting on Author, Needs Re-Review, Approved, Waiting on CI Maintainers, Merged |
| Repo | vllm, amd-kernels |
| Model | DeepSeek-V4.1-Flash, GLM-5.4, Kimi, MiniMax-M3.1, Qwen-VL family, MiniCPM, Other |
| Feature | ViT CUDA Graph, amd-kernels FlyDSL, MoE / EPLB, Attention, KV Cache / Offload, Frontend, Multimodal, ROCm, Other |
| Type | Bugfix, Perf, Feature, CI, Doc, Test, Refactor, Security, Other |

Rule format (a PR joins every group whose rule matches; a dimension with no match gets `Other`):

```yaml
dimensions:
  - id: model
    name: Model
    groups:
      - id: dsv41-flash
        name: DeepSeek-V4.1-Flash
        match:
          title_tags: ["DSv4.1", "DeepSeek-V4.1"]   # [Tag] in the title, case-insensitive
          title_regex: ["DeepSeek-V4\\.1"]
          labels: ["deepseek"]
          paths: ["vllm/model_executor/models/deepseek_v4*"]  # fnmatch on changed files
          repos: ["Inferact/amd-kernels"]            # the PR's repository
        only_repos: []                               # optional: restrict the group to repos
```

All `match` keys are OR-ed; `only_repos` is AND-ed with them. A title tag such as `[CI/Build]` also yields its `/`-separated parts (`ci`, `build`). `config/overrides.yaml` can force groups for one PR. Changed-file paths are fetched in the same GraphQL query as the PR (first 100 files).

Primary group: a PR's tags in a dimension keep the order of the groups in `config/categories.yaml` (override `groups` keep their own order), and the first one is its primary group, the only one it is listed under when grouping by that dimension. Groups are therefore ordered from specific to broad; in Feature, ROCm comes last (decided 2027-01-01), so `[ROCm][MoE] ...` is listed under MoE / EPLB and `[MM][CG] ...` under ViT CUDA Graph rather than Multimodal. On 2027-01-01, 45 PRs had several Feature tags and 3 several Type tags; Model, Repo and Status have one tag per PR.

GitHub labels that vllm's labeler bot applies from changed paths (e.g. `ci/build` for any Dockerfile change, `documentation` for any doc change) are not used for the Type dimension, because they say what files changed, not what the PR is.

## 8. Manual overrides (`config/overrides.yaml`)

```yaml
prs:
  - pr: vllm-project/vllm#78349
    add: true                 # track even without a request or review
    added_at: 2027-01-01      # optional, used as request time for queue order
    note: "Blocks the DSv4.1 release"
    groups:                   # replace the rule result for these dimensions
      feature: [rocm]
  - pr: vllm-project/vllm#77606
    hide: true                # never show
```

## 9. Page

Single page, English, static.

```
+---------------------------------------------------------------------------+
| (avatar) PR Review Mailbox                [Request Review]      [☀/☾]     |
| Updated 12 min ago                                                         |
+---------------------------------------------------------------------------+
| [Queued 12][Waiting on Author 8][Needs Re-Review 3][Approved 2][Waiting on CI Maintainers 1][Merged 246] |
| vllm 21 · amd-kernels 4 · median wait 3d                                   |
+---------------------------------------------------------------------------+
| Group by: (Status) Repo Model Feature Type     Search [____________]      |
| Filters: [ROCm x] [DeepSeek-V4.1-Flash x]                    Clear        |
+---------------------------------------------------------------------------+
| ▾ Queued (12)                                                              |
|   vllm#78349  [ROCm][Perf][DSv4.1] Prefill indexer top-512 ...             |
|       by alice · requested by bob (#4) · waiting 3d · ROCm DSv4.1 Perf      |
|       note: Blocks the DSv4.1 release                                      |
|   ...                                                                      |
| ▾ Waiting on Author (8)                                                    |
| ▾ Needs Re-Review (3)                                                      |
| ▾ Approved (2)                                                             |
| ▾ Waiting on CI Maintainers (1)                                            |
| ▸ Merged (246)             (first 50 rows, then [Show 50 more (196 left)]) |
+---------------------------------------------------------------------------+
```

- Reload and Run sync: a **↻ Reload** button next to "Updated … ago" re-fetches `data.json` (`?t=<now>`, `cache: "no-store"`) and re-renders in place, keeping group-by, filters and search, then says "New data loaded." or "Already the latest sync.". It does not start a sync and costs no GitHub API call, so it is open to everyone. Starting a sync needs write access (`workflow_dispatch`), and a static page cannot hold a token, so the footer only links **Run sync** to the workflow page (`/actions/workflows/update.yml`), where the reviewer clicks Run workflow; visitors see no run button there. Rejected alternatives: a prefilled "refresh" issue (spams issues, open to abuse) and a token-holding proxy such as a Cloudflare Worker (an extra backend to run).
- Stat cards: one per status, plus a line with the open count, per-repo open counts and the median wait of `Queued` PRs. Clicking a card shows only that status; clicking it again clears the filter.
- Group by: Status (default), Repo, Model, Feature, Type. Groups are `<details>` elements; all are open except "Merged" in the Status view. Empty groups are hidden. A PR is listed exactly once per view: under its first tag in the grouped dimension (its primary group, §7), even when it has several tags there; the other tags stay on the row and work as filters. Inside a group open PRs are sorted by request time, merged PRs by merge time (latest first) after the open ones.
- Merged PRs appear in the Status view only, unless the Merged status is selected as a filter (e.g. click the Merged card, then group by Model to see merged PRs per model). In any group at most 50 merged rows are shown first; a "Show 50 more (N left)" row appends the next 50 in place, so the open `<details>` is not re-rendered.
- Each row: `repo#number`, title, Draft badge, then "by <author> · requested by @<requester> (#<issue>) [VIP] · <status-specific age>", clickable tags (status colored, `other` omitted), and a note line with the override note and the requesters' notes.
- Tags on each row are clickable and add a filter; filters across dimensions are AND-ed, within one dimension OR-ed.
- Search matches title, number, author and requester.
- Group-by, filters and search are kept in the URL hash so a view can be shared.
- Icons: the favicon, the `apple-touch-icon` and the header logo are the reviewer's GitHub avatar, so they follow avatar changes. The favicon must be round, and browsers do not apply CSS to favicons, so `scripts/favicon.py` (run by the workflow after `sync.py`) downloads `https://github.com/<reviewer>.png` and writes `site/favicon.png`: 128 px, cut to a circle with a 4 px light blue ring `#54aeff` (about 1 px at tab size), drawn at 4x and downscaled once for anti-aliased edges, on a transparent background (generated, git-ignored; a failure only warns). The header logo loads `https://github.com/<reviewer>.png` directly and is rounded with CSS (no ring; only the favicon has it); iOS rounds the `apple-touch-icon` itself. The login in `site/index.html` must match `reviewer` in `config/settings.yaml`.
- Font: [LXGW Yozai](https://github.com/lxgw/yozai-font) v0.868 (SIL OFL 1.1), `15px/1.5 "Yozai", -apple-system, "Segoe UI", "Noto Sans", sans-serif` on `body`; every control inherits it (`font: inherit`). The official TTFs are about 15 MB each, so `scripts/build_fonts.py` (dev-only, fonttools + brotli) keeps ASCII, Latin-1, general punctuation, arrows and the UI symbols (▸ ▾ ↻ ☀ ☾ ✉ ✕) as WOFF2 in `site/fonts/` (about 24 KB per weight, committed with `OFL.txt`). Two faces: Regular for 400 and Medium for 500-700 (the release has no Bold, so bold text is Medium). The regular face is preloaded; `font-display: swap`. Self-hosted rather than the `@chinese-fonts/yozai` CDN package: no third-party request, and the CDN has the older v0.85. Subsetting is allowed by the OFL; the reserved names are only "Y.Oz" / "YOz".
- Theme: dark by default for a first visit, regardless of the OS setting (decided 2027-01-01); the toggle stores the choice in `localStorage`, which wins on later visits. An inline script in `<head>` sets the theme before the first paint. Colors are CSS variables on `:root` and `[data-theme="dark"]` (GitHub-like palette, one color per status).
- Caching: GitHub Pages serves every file with `cache-control: max-age=600`, so a browser could combine a cached old `styles.css` with a newer page (seen 2027-01-01: status colors looked wrong after the recolor). The workflow therefore rewrites the asset links in `site/index.html` to `styles.css?v=<commit>` and `app.js?v=<commit>` before upload; `data.json` is fetched with `cache: "no-cache"`.
- Security: all text from GitHub is inserted with `textContent` (never `innerHTML`); links are built only from validated `owner/repo/number`.

### 9.1 `data.json` schema

```json
{
  "generated_at": "2027-01-01T08:17:00Z",
  "reviewer": "shen-shanshan",
  "mailbox_repo": "shen-shanshan/pr-review-mailbox",
  "repos": ["vllm-project/vllm", "Inferact/amd-kernels"],
  "dimensions": [
    {"id": "status", "name": "Status", "groups": [{"id": "queued", "name": "Queued"}]},
    {"id": "model", "name": "Model", "groups": [{"id": "dsv41-flash", "name": "DeepSeek-V4.1-Flash"}, {"id": "other", "name": "Other"}]}
  ],
  "prs": [
    {
      "repo": "vllm-project/vllm",
      "number": 78349,
      "title": "...",
      "url": "https://github.com/vllm-project/vllm/pull/78349",
      "author": "alice",
      "draft": false,
      "state": "open",
      "created_at": "...",
      "status": "queued",
      "queue_position": 1,
      "sources": ["request", "reviewed", "manual"],
      "requests": [{"issue": 4, "requester": "bob", "vip": false, "created_at": "...", "notes": "..."}],
      "requested_at": "...",
      "vip": false,
      "last_review": {"state": "COMMENTED", "submitted_at": "..."},
      "last_push_at": "...",
      "closed_at": null,
      "merged": false,
      "note": "...",
      "needs_team_approval": [{"team": "vllm-ci-maintainers", "paths": [".buildkite"]}],
      "tags": {"status": ["queued"], "repo": ["vllm"], "model": ["dsv41-flash"], "feature": ["rocm"], "type": ["perf"]}
    }
  ]
}
```

`dimensions` lists Status and Repo first, then the configured dimensions, each ending with an `other` group. `state` is `open` or `merged`; `queue_position` is set only for `queued` PRs; `needs_team_approval` is non-empty only for `waiting_on_ci` PRs. Request `notes` are whitespace-collapsed and cut to 200 characters when `data.json` is built. `site/data.json` is generated and git-ignored.

## 10. Testing

- `tests/` uses `unittest` (`python -m unittest discover -s tests`) with API-shaped objects built by `tests/helpers.py`: PR-ref parsing, validation, status rules, classification, queue order, intake decisions (ack / duplicate / invalid / close), marker idempotency and forged-marker rejection. `.github/workflows/test.yml` runs them on every push and PR.
- `scripts/sync.py --dry-run` prints the comments and label changes it would make and writes `site/data.json`, without writing to GitHub.
- Local preview: `python -m http.server -d site` after a dry run. Screenshots in light and dark themes were checked with headless Chromium (Playwright) during development.

## 11. Rollout

1. Implement and test locally with `--dry-run` against the real API.
2. Make the repository public, enable Pages with source "GitHub Actions", add the `MAILBOX_TOKEN` secret (labels are created by the first run).
3. Push; first run deploys the page; open one test request issue end to end.

## 12. Open questions / future

- Trend charts would need persisted snapshots (e.g. a `data` branch); deferred.
- Whether to also show CODEOWNERS-requested PRs as an optional, collapsed section.
- Per-PR review priority (P0 / P1 in overrides); deferred by the reviewer on 2027-01-01. VIP requesters (§6.1) cover the main use.

## Changelog

- 2027-01-01 v0.1: initial design.
- 2027-01-01 v0.2: no review priority in v1 (queue order = request time); issue form fields carry placeholders and an intro block as the request template.
- 2027-01-01 v0.3: first implementation. Merge commits do not count as pushes; path-based labels (`ci/build`) not used for Type; model group Kimi-K2 renamed Kimi; manual add without `added_at` uses the PR creation time; dup / reject / done markers and trusted-comment rule; groups open by default except Recently done; `data.json` fields finalized.
- 2027-01-01 v0.4: an approval stands through later pushes; only a re-request moves an approved PR to Needs re-review.
- 2027-01-01 v0.5: first deployment showed GITHUB_TOKEN search cannot see other repos; reads now use the required MAILBOX_TOKEN, writes keep GITHUB_TOKEN.
- 2027-01-01 v0.6: favicon and header logo use the reviewer's GitHub avatar.
- 2027-01-01 v0.7: favicon is a generated round PNG of the avatar (scripts/favicon.py).
- 2027-01-01 v0.8: removed the "Open requests" header link (and `request_label` from data.json).
- 2027-01-01 v0.9: new status Waiting on CI maintainers (approved by the reviewer, but a ruleset still requires vllm-ci-maintainers for the changed files); full file list for PRs with more than 100 files; stat cards top-aligned.
- 2027-01-01 v0.10: statuses renamed to title case and reordered (Queued, Waiting on Author, Needs Re-Review, Approved, Waiting on CI Maintainers, Merged) with new colors (gray, red, yellow, green, blue, purple); Recently done renamed Merged and now lists merged PRs only (status id `done` -> `merged`).
- 2027-01-01 v0.11: deploy adds `?v=<commit>` to styles.css / app.js links so cached old assets are never mixed with a newer page.
- 2027-01-01 v0.12: Merged lists every merged PR the reviewer reviewed, over all time (`done_retention_days` removed); merged search split by year above 1000 results; merged PRs shown only in the Status view or with the Merged filter; Merged groups paginated 50 rows at a time.
- 2027-01-01 v0.13: merged-PR archive `data/merged_archive.json` (cutoff 2027-01-01, 246 PRs); syncs fetch only PRs merged since the cutoff (about 9 s instead of 50 s); monthly roll committed by the workflow.
- 2027-01-01 v0.14: page font changed to Times New Roman (15 px).
- 2027-01-01 v0.15: page font changed to LXGW Yozai (self-hosted Latin WOFF2 subset, Regular + Medium).
- 2027-01-01 v0.16: issue events run the sync only for `review-request` issues; concurrency moved to the sync job.
- 2027-01-01 v0.17: ↻ Reload button (re-fetch data.json in place, for everyone) and a footer Run sync link to the workflow page (maintainer only); ↻ added to the font subset.
- 2027-01-01 v0.18: VIP requesters (`vips` in settings: Fangzhou-Ai, whx-sjtu) go to the front of the queue, get a VIP note in the bot reply and a VIP badge on the page; a VIP request takes over a PR requested earlier by a non-VIP.
- 2027-01-01 v0.19: thin black ring around the favicon (header avatar unchanged).
- 2027-01-01 v0.20: favicon ring color changed from black to dark blue `#0b3d91`.
- 2027-01-01 v0.21: favicon ring color changed to light blue `#54aeff`.
- 2027-01-01 v0.22: `shen-shanshan` added to the VIP list.
- 2027-01-01 v0.23: each PR is listed once per group-by view, under its primary (first) group; Feature groups reordered specific-first with ROCm last.
- 2027-01-01 v0.24: default theme is dark (no longer follows the OS setting); a saved toggle choice still wins.
- 2027-01-01 v0.25: header button renamed from "Request a review" to "Request Review".
- 2027-01-01 v0.26: issue form renamed "Request Review" and its title prefix `[Request Review] `; README sections renamed to match.
