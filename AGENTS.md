# AGENTS.md — rules for every AI agent working in this repo

This repo is the Comfort Plus Laundry app (Django REST API in `api/`, React + Vite + TypeScript in `client/`).
It is built by a two-model team: one model writes, the other reviews. Read these before any change:

1. `docs/engineering/STANDARDS.md` — how code must look (structure, money/VAT, branches, security, tests).
2. `docs/engineering/TEAM-WORKFLOW.md` — who does what, the gates, what needs the owner's approval.
3. `docs/engineering/REVIEW-CHECKLIST.md` — what the reviewer checks on every PR.

## Hard rules (never break)

- Never push to `main`. Work on a branch, open a PR, one topic per PR.
- Never commit secrets, `.env` files, customer data, phone numbers or database dumps.
- Never change money, VAT, payment, discount or permission logic without tests that cover the change.
- Never edit an applied migration. Add a new one. A migration that drops or rewrites data needs a written recovery plan in the PR.
- Never weaken branch isolation: every query for orders, customers, payments and reports is scoped to the user's branches.
- Keep the existing patterns (see STANDARDS.md). Do not add a new library, framework or pattern without a decision note in `docs/decisions/`.
- Small and boring beats clever. If a change grows past ~400 changed lines (excluding tests and migrations), split it.
- If a requirement is unclear, stop and ask in the PR; do not guess on business rules.

## Before you open a PR

```bash
# backend (from api/)
python manage.py check && python manage.py makemigrations --check --dry-run && python manage.py test
ruff check --select E9,F63,F7,F82 .
# frontend (from client/)
npm run lint && npm run build
```

CI runs the same commands. A red CI is never merged.
