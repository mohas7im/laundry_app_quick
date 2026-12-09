# AI review

`review.ps1` asks ChatGPT (Codex CLI) for an independent review of a PR and posts it as a PR comment.

```powershell
powershell -ExecutionPolicy Bypass -File tools/ai-review/review.ps1 -Pr 12
```

Needs `gh` and `codex` logged in on the machine (today: PC-066). The reviewer runs read-only and gets the checklist, the standards, the PR description, the diff and the changed files.
A PR is merged only with green CI and `VERDICT: APPROVE` (see `docs/engineering/TEAM-WORKFLOW.md`).
