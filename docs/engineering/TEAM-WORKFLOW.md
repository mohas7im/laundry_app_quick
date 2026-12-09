# Team workflow

The app is built by a small AI team with one human owner. This page says who does what and which gates every change passes.

## Roles

| Role | Who | Does |
|---|---|---|
| Owner | Salman (IT Manager) | Sets priorities, approves big changes and every go-live. Gets a short summary; never has to read code. |
| Lead / author | Claude | Plans the work, writes code, tests and docs, opens PRs, fixes review findings, runs deploys. |
| Reviewer | ChatGPT (Codex) | Independently reviews every PR against `REVIEW-CHECKLIST.md`, designs edge-case tests for risky changes, does security review. Never reviews its own code. |
| Second opinion | Both models | Architecture, data-model, security and hosting decisions: each writes its view, the decision note records the outcome. |

Roles can be swapped per task if the record shows one model does a job better; the author and reviewer of one PR are always different.

## Flow of one change

1. **Ticket**: a line on the gap list / staff request, with the business rule written in plain words. Unclear rule → ask the owner first.
2. **Plan** (risky changes only: money, VAT, payments, permissions, branch data, migrations): the author writes the plan in the PR description; the reviewer lists "what could go wrong" before code is written.
3. **Build** on a branch; tests included; local checks pass (see AGENTS.md).
4. **PR** with the template filled in.
5. **CI gate**: backend check, migrations check, tests; frontend lint and build. Red = stop.
6. **Review gate**: the reviewer posts a review comment on the PR with a verdict: `APPROVE`, `CHANGES` or `BLOCK`. The author fixes and asks again. Max 3 rounds, then the owner decides.
7. **Merge**: only when CI is green and the reviewer says `APPROVE`, both for the same (latest) commit. A new push needs a new review. Review rules are read from `main`, so a PR cannot change the rules it is judged by. Squash merge.
8. **Test site**: deployed to test.comfortlaundry.com with sample data; smoke check (login, new order, payment, collection).
9. **Owner OK for live**: the owner gets a release summary (template below) and replies OK.
10. **Live**: deploy with backup first, health check, automatic rollback on failure. CHANGELOG updated.

## What needs the owner's OK

- Every go-live to the live app.
- Before work starts: anything that changes money/VAT rules, prices, permissions, what staff see on the counter, data migrations, new paid services, hosting/security changes.
- Not needed: internal refactors, tests, docs, fixes that do not change behaviour (they still pass both gates).

## Release summary (sent to the owner)

```
Release <date> — <one-line title>
What staff will notice: …
What changed inside: …
Tested: CI ✅  review ✅  test site ✅ (what was clicked)
Database change: none / yes (backup taken, recovery: …)
Risk: low / medium / high — why
If something goes wrong: rollback in ~2 min (automatic on failed health check)
Reply OK to go live.
```

## Weekly

- Short report to the owner: shipped, in progress, staff requests and errors from the help bot, anything blocked.
- Reviewer re-runs an audit of anything touched heavily that week.
