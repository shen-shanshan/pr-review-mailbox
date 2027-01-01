# pr-review-mailbox

[English](README.md) | 简体中文

[@shen-shanshan](https://github.com/shen-shanshan) 的公开 review 队列和留言信箱：一个 GitHub Pages 网页，展示 [vllm-project/vllm](https://github.com/vllm-project/vllm) 和 [Inferact/amd-kernels](https://github.com/Inferact/amd-kernels) 中正在等待 review 的 PR，并提供一键请求 review 的入口。

**网页：** https://shen-shanshan.github.io/pr-review-mailbox/

## Request Review

1. 点击网页上的 **Request Review**（或[直接打开表单](https://github.com/shen-shanshan/pr-review-mailbox/issues/new?template=review-request.yml)）。
2. 按行填写 PR，可以是链接，也可以是 `owner/repo#number`；备注可选。
3. 提交。几分钟内机器人会回复每个 PR 在队列中的位置，PR 也会出现在网页上。
4. 每当这些 PR 收到 review，你都会在 issue 里被 @ 通知。
5. 所有 PR 都合入或关闭后，issue 会自动关闭。

本项目 VIP（名单在 `config/settings.yaml` 中）提交的请求永远排在队列最前面；bot 的回复会说明这一点，页面上请求者旁边也会显示 **VIP** 徽章。

只接受上面两个仓库中处于 open 状态的 PR。已经在队列里的 PR 会关联到之前的请求；没有任何可排队 PR 的 issue 会附上原因后关闭。

## 网页展示内容

网页列出通过本信箱请求的 PR，以及已经 review 过的 PR。GitHub 通过 CODEOWNERS 自动请求的 PR 不在其中。

| 状态 | 含义 |
|---|---|
| Queued（灰色） | 还没 review，按请求时间排队 |
| Waiting on Author（红色） | review 过，等待作者回应 |
| Needs Re-Review（黄色） | 作者再次请求 review；或者未 approve 时，作者在 review 之后推了新 commit（merge `main` 不算） |
| Approved（绿色） | 已 approve；之后即使有新 commit 也保持 Approved，除非作者再次请求 review |
| Waiting on CI Maintainers（蓝色） | 已 approve，但 PR 改了 CI 相关文件（vllm ruleset 中列出的 `.buildkite`、`docker`、`requirements` 等），还需要 `vllm-ci-maintainers` 成员 approve 才能合入 |
| Merged（紫色） | vllm 和 amd-kernels 中所有 review 过（提交过任意 review）且已合入的 PR，不限时间 |

- 顶部统计卡片显示各状态的数量，点击某张卡片只看该状态。
- 已合入的 PR 只在 Status 视图中列出（每次显示 50 个，底部 **Show more** 按钮继续展开）；其它分组方式只显示 open 的 PR，除非选中了 Merged 卡片。
- **Group by** 可按 Status、Repo、Model、Feature、Type 分组。PR 会根据标题 tag、label 和改动文件自动打标签。一个 PR 可以有多个标签，但在每种分组方式下只会出现在一个组里：按 `config/categories.yaml` 中分组的顺序取第一个匹配的组（具体的组在前，例如 ROCm 是 Feature 的最后一组）。
- 点击任意标签即可按它筛选；搜索框支持标题、编号、作者和请求者。当前视图保存在 URL 中，可以直接分享。
- **↻ Reload**（在 "Updated … ago" 旁边）会加载最新一次同步的数据，不刷新整个页面，也不会丢失当前的分组和筛选；它不会触发同步。
- 页面底部的 **Run sync** 供仓库所有者使用：打开 workflow 页面后点 **Run workflow** 即可立即触发一次同步。
- 页面默认为 dark mode；右上角按钮切换 light / dark 主题，选择会被记住。
- 网站图标（浏览器标签页和页面左上角）使用 reviewer 的 GitHub 头像，显示为圆形；浏览器标签页图标带一圈浅蓝色细边框。

## 工作原理

GitHub Actions workflow（[`update.yml`](.github/workflows/update.yml)）每小时运行一次，有新建或编辑的请求 issue 时（不带 `review-request` label 的 issue 会被忽略）、以及每次 push 到 `master` 时也会运行。它会：

1. 读取 open 的请求 issue，并搜索已经 review 过的 PR；
2. 拉取 PR 信息，算出状态和标签；
3. 按需回复请求 issue、打 label、关闭 issue；
4. 生成 `data.json`，并把静态页面部署到 GitHub Pages；CSS / JS 链接带上 commit 版本号，避免浏览器把缓存的旧文件和新页面混用。

截止日期之前合入的 PR 保存在 [`data/merged_archive.json`](data/merged_archive.json) 中，每次运行只拉取截止日期之后合入的 PR（一次同步约 10 秒）。每月 1 号 workflow 会把截止日期挪到当天并提交归档；也可以在 Actions 页面用 **Run workflow → roll_archive** 手动滚动。其余数据每次运行都重新计算，请求 issue 的处理状态保存在机器人评论里的隐藏标记中。完整设计见 [docs/DESIGN.md](docs/DESIGN.md)。

## 配置（仓库所有者）

所有配置都在 `master` 的 `config/` 目录下，push 后几分钟内生效。

| 文件 | 作用 |
|---|---|
| [`config/settings.yaml`](config/settings.yaml) | reviewer 账号、允许的仓库、ruleset 要求的团队（`required_teams`；`vllm-ci-maintainers` 成员名单需手动保持最新）、VIP 名单（`vips`） |
| [`config/categories.yaml`](config/categories.yaml) | Model、Feature、Type 分组规则（标题 tag、标题正则、label、改动文件路径、仓库） |
| [`config/overrides.yaml`](config/overrides.yaml) | 对单个 PR 的手动调整：`add`（不经请求直接加入）、`hide`、`note`、`groups` |

`config/overrides.yaml` 示例：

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

## 本地开发

```bash
pip install -r requirements.txt
python -m unittest discover -s tests              # 单元测试
python scripts/sync.py --dry-run                  # 使用真实数据，不写入 GitHub
python scripts/sync.py --dry-run --roll-archive   # 同时重建 data/merged_archive.json
python scripts/favicon.py                         # 用头像生成圆形 favicon
python -m http.server -d site 8000                # 在 http://localhost:8000 预览
```

`sync.py` 用 `MAILBOX_TOKEN` 读取、用 `GITHUB_TOKEN` 写入，两者互为后备，都没有时使用本地 `gh` 登录。加 `--dry-run` 时只打印将要发的评论、label 和关闭操作，不真正执行。

## 部署

1. 把仓库设为 public。
2. Settings → Pages → Source 选择 **GitHub Actions**。
3. 创建一个 [fine-grained personal access token](https://github.com/settings/personal-access-tokens/new)，**Repository access 选 Public repositories**，不加任何额外权限，保存为仓库 secret `MAILBOX_TOKEN`（Settings → Secrets and variables → Actions，或 `gh secret set MAILBOX_TOKEN`）。
4. push 到 `master`（或手动运行 workflow）。第一次运行会创建 label 并部署网页。

`MAILBOX_TOKEN` 只用于读取（搜索和拉取 PR 信息），因为内置的 `GITHUB_TOKEN` 搜索不到其它仓库。回复、打 label、关闭 issue 仍使用内置的 `GITHUB_TOKEN`，因此显示为 `github-actions[bot]` 发出。

## 参与贡献

请先阅读 [AGENTS.md](AGENTS.md)。每次调整设计或新增功能，都必须同步更新 [docs/DESIGN.md](docs/DESIGN.md) 和两份 README（[README.md](README.md) 与本文件）。

## 许可证

[GPL-3.0](LICENSE)。页面字体为 [霞鹜悠哉体 LXGW Yozai](https://github.com/lxgw/yozai-font)（SIL OFL 1.1，见 [site/fonts/OFL.txt](site/fonts/OFL.txt)），以 `scripts/build_fonts.py` 生成的拉丁字符子集自托管。
