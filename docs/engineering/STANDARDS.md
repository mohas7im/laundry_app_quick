# Engineering standards

These are the rules for code in this repo. They describe how the code already works, so new code fits in.
If a rule is wrong, change it in a PR with a reason; do not ignore it.

## 1. Shape of the repo

```
api/                Django 6 + Django REST Framework, Python 3.12, PostgreSQL 16
  config/           settings, root urls
  common/           shared helpers: results/errors (results.py), DRF glue (drf.py), pagination
  accounts/         users, login (JWT), branch access helpers (access.py)
  <app>/            one Django app per business area: models, serializers, views, urls, tests
client/             React 19 + Vite + TypeScript, Tailwind, shadcn/base-ui components, Redux Toolkit
  src/app/          router, store, app shell
  src/components/   shared UI (components/ui = generated shadcn parts: do not hand-edit without reason)
  src/features/<area>/  pages, components, api hooks for one business area
  src/lib/          api client, auth, formatting helpers
docs/               engineering rules, decisions, database notes, audits
```

New code goes in the app or feature it belongs to. A new Django app or a new top-level folder needs a decision note.

## 2. Backend (api/)

- **Business rules live in plain modules**, not in views: e.g. `orders/pricing.py`, `orders/workflow.py`, `orders/payments.py`, `orders/approval.py`. Views validate input, call the rule, return the result. Serializers shape data; they do not hold business decisions.
- **Errors** go through `common/results.py` and `common/drf.py`, so the client always gets the same error shape. Do not invent a new error format.
- **Branch isolation**: use the helpers in `accounts/access.py` (`get_active_branch`, `branch_permission`, `branch_menu_permission`). Every list/detail endpoint for branch data filters by branch. A test must prove that a user of branch A cannot read or change branch B.
- **Permissions**: every endpoint declares its permission. No endpoint is open except login and health.
- **Money**: `DecimalField(**MONEY)` (2 decimal places, AED). Never `float` for money. Prices are **VAT-inclusive**; the rate comes from settings (`VAT_RATE`, 5 %). Totals, discount and VAT are computed only in `orders/pricing.py` (`money()` rounds to 0.01 with `ROUND_HALF_UP`); do not recompute them anywhere else.
- **History, not overwrite**: paid orders, prices and payments keep their history (edit reasons, price history, status history). Do not delete financial rows; cancel or reverse them.
- **Migrations**: one migration per logical change, reviewed like code. Never edit an applied migration. Data migrations are reversible or carry a written recovery note.
- **Queries**: avoid N+1 (`select_related` / `prefetch_related`); paginate lists.
- **Settings and secrets** come from environment variables only.
- **Style**: `ruff` for lint and import order. Type hints on new functions. Functions under about 60 lines; files under about 500 lines (split by topic when they grow).

## 3. Frontend (client/)

- One feature folder per business area. Pages in `pages/`, pieces in `components/`, server calls through `src/lib/api` and the feature's hooks. No raw `fetch`/`axios` calls inside components.
- TypeScript strict; no `any` in new code unless a comment says why.
- Reuse `components/ui` and `components/data-table` instead of building new tables, dialogs or buttons.
- Money on screen: always AED with 2 decimals, formatted by `formatMoney` in `src/lib/format.ts`. The client never decides VAT or totals; it shows what the API returns.
- Every form: loading, error and empty states; submit disabled while saving; server errors shown next to the field.
- Text staff see is plain, short, in sentence case. Touch targets at least 40 px (counter tablets).
- Pages under about 400 lines. `orders/pages/new-order-page.tsx` (about 970 lines) is the known exception and is split the next time it is changed.
- `oxlint` must report 0 errors.

## 4. Tests

- Every bug fix comes with a test that fails before the fix.
- Must-have coverage (grow it before adding features around it): login and permissions, branch isolation, order totals with discount/VAT/delivery charge, payments and cash-up shifts, order edit/cancel with reasons.
- Tests use the Django test runner against PostgreSQL, as CI does. No test may use real customer data.

## 5. Security

- No secrets, `.env` files, dumps, customer names or phone numbers in the repo, logs or PR text. Use made-up sample data.
- Validate every input on the server. Never trust the client for prices, discounts, VAT, totals or permissions.
- Log who changed what for money and order actions.
- New dependencies: pinned, widely used, maintained; justify in the PR.

## 6. Commits and PRs

- Branch names: `feature/...`, `fix/...`, `chore/...`, `docs/...`.
- Commit messages: imperative, say what and why ("Orders: block cash payment without open shift").
- PR description uses the template: what changed, why, how it was tested, risk, rollback, screenshots for UI.
- One topic per PR; about 400 changed lines max, excluding tests and migrations.

## 7. Documentation

- `docs/decisions/NNNN-title.md` for any decision that is expensive to reverse (new library, data model change, hosting, security).
- `docs/runbooks/` for operations (deploy, rollback, restore a backup).
- `CHANGELOG.md` gets a plain-language line per release, written for the owner.
