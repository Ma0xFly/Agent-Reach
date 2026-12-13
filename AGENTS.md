# Agent-Reach（fork）

这是 [`Panniantong/Agent-Reach`](https://github.com/Panniantong/Agent-Reach) 的 fork，自己的仓库是
[`Ma0xFly/Agent-Reach`](https://github.com/Ma0xFly/Agent-Reach)。远端约定、已改文件清单和同步步骤见
[`docs/FORK.md`](docs/FORK.md)，动手前先读它——**绝不向上游 push 或开 PR**。

## Agent skills

### Issue tracker

Issues 和 spec 都在 fork 的 GitHub Issues（`Ma0xFly/Agent-Reach`），用 `gh` CLI。**每条 `gh` 命令都要显式带
`--repo Ma0xFly/Agent-Reach`**：本仓库的 `origin` 指向上游，不带 `--repo` 时 `gh` 会推断成上游。见
`docs/agents/issue-tracker.md`。

### Triage labels

五个标准角色，标签名与角色名相同：`needs-triage`、`needs-info`、`ready-for-agent`、`ready-for-human`、
`wontfix`。见 `docs/agents/triage-labels.md`。

### Domain docs

single-context：`GLOSSARY.md` 在仓库根，ADR 在 `docs/adr/`（两者目前都还不存在，缺失时静默跳过）。见
`docs/agents/domain.md`。
