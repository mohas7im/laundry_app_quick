# 0001 Two-model AI team with automated gates

Date: 2026-12-09
Status: accepted (owner: Salman)

## Context

The app is built mainly by AI. The owner has little time to review code, and the junior developer will not review or merge.
The risk is code that works today but is messy, inconsistent or unsafe for money and branch data.

## Decision

- One team, two models: Claude writes, ChatGPT (Codex) reviews independently. Author and reviewer of a PR are always different.
- Shared written rules for both: `AGENTS.md`, `docs/engineering/STANDARDS.md`, `REVIEW-CHECKLIST.md`, `TEAM-WORKFLOW.md`.
- Every PR passes two gates: CI (checks, migrations, tests, lint, build) and a reviewer verdict.
- The owner approves every go-live from a short plain-language release summary, and approves up front any change to money/VAT, permissions, data migrations or hosting.
- An independent review by ChatGPT of this plan (2026-12-09) rated it "good with changes"; its changes are built in: release summary for the owner, enforceable gates, tested backups, synthetic test data, no routine two-model architecture reviews.

## Consequences

- Slower than "just push", but every change is checked twice and documented.
- Until branch protection is on (needs repo admin), the gates are followed by rule, not enforced by GitHub. Turning on protection for `main` is a pending task.
- The same setup is meant to be reused for later projects; regulated projects add qualified human reviewers.
