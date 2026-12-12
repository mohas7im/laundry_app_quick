# Live deployment: Comfort Plus Laundry, Khalifa City (since 24 Nov 2026)

Runs on the Crown AI box (Ubuntu, Docker) behind a Cloudflare tunnel. Isolated Docker network `hq-net`.

| Container | Image | Role |
|---|---|---|
| hq-db | postgres:16 | database (volume `hq-pgdata`), not published to the host |
| hq-api | python:3.12-slim + venv volume | Django via gunicorn (3 workers), `DJANGO_SETTINGS_MODULE=pilot_settings`, `PYTHONPATH=/overlay` |
| hq-web | nginx:alpine | serves `client/dist`, proxies `/api/` to hq-api (see `nginx.conf`: large header buffers for the auth cookies) |
| hq-tunnel | cloudflare/cloudflared | public HTTPS link (quick tunnel for now; a named tunnel + domain is next) |

- `pilot_settings.py`: imports `config.settings`, adds the tunnel host to ALLOWED_HOSTS / CSRF_TRUSTED_ORIGINS and trusts X-Forwarded-Proto.
  It is mounted read-only at `/overlay` next to the code (`/app`), so the repo's `config/settings.py` stays untouched.
- `nginx.conf`: larger header buffers (the auth cookie of a role with many permissions is over nginx's default, login then
  fails with 502), hashed `/assets/` cached for a year, `index.html` never cached.
- `rebuild.sh`: front-end build that keeps the older hashed asset files, so a tab opened before an update keeps working.
- gunicorn 23.0.0 is installed in the venv on the box; it is not in `api/requirements.txt` (the test site installs the
  same version in its image).
- Secrets (DB password, DJANGO_SECRET_KEY) live only in an env file on the box (0600), never in Git.
- Owner sign-in with Google is off until `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET`, `GOOGLE_OAUTH_REDIRECT_URI`
  and `OWNER_GOOGLE_EMAILS` are in that env file. Steps: `docs/runbooks/google-signin.md`.
- Backup: `backup.sh` daily at 19:30 UTC (23:30 Dubai; the box clock is UTC), `pg_dump -Fc`, 30 days kept on the box.
  The copy in this folder writes to a temporary file (0600 from the start), checks the archive and only then gives it its
  final name, so a failed dump never looks like a backup. The box still runs the older one-line version (11 Dec 2026);
  install this one at the next maintenance.

## What is live, and what is only in Git (checked 11 Dec 2026)

Live code = commit `a6ffd28` plus:

| Change | PR | Live? |
|---|---|---|
| Branding, receipt / Tax Invoice, orders list, delivery switch, plain invoice numbers (3001, ...) | #1 (up to "Delivery / Pickup switch") | yes |
| Custom items and changed prices, migration `orders/0009_line_price_change` | #2 | yes (28 Nov) |
| Cash never blocked, first cash payment opens the shift | #3 | yes (29 Nov) |
| Invoice numbering chosen in Configuration (`company/0004_invoice_numbering`, `orders/0010_order_number_help`) | #1 | **no** |
| Plain page descriptions, simple login page, dashboard with charts | #1 | **no** |
| Customer type, owner report endpoints (`customers/0004_customer_customer_type`) | main (#6) | **no** |

Migration order: the live database has `orders/0009_line_price_change`, so the order-number migration of this branch is
`orders/0010_order_number_help` and depends on it. Do not rename `0009_line_price_change`.

The next live update therefore runs three migrations (`customers/0004`, `company/0004`, `orders/0010`). `company/0004`
switches a database that already has plain invoice numbers to "one sequence" and continues after the highest number.
Run them on the test site (below) first: it holds a copy of the live data.

## Test site (laundry VPS, since 11 Dec 2026)

A second copy of the app for trying changes before they go live. It is not on the AI box.

- Folder `/srv/comfort-test` on the laundry VPS, Docker Compose: postgres:16, api (python:3.12-slim + gunicorn),
  web (nginx with this folder's `nginx.conf`), cloudflared. No port is published; the firewall allows SSH only.
- Code: branch `test/phase-b` (main + the open PRs to be tested together).
- Settings: `test_settings.py` on the VPS only (same pattern as `pilot_settings.py`), secrets in a root-only env file.
- Data: last night's backup of the live database, restored every night, then `migrate`. Anything entered on the test
  site is lost at the next refresh. Customer data stays on the VPS; the backup file is copied there and nowhere else.
- No e-mail leaves the test site (console backend).

## Go-live data (`seed/`, run with `manage.py shell -c "exec(open(...).read())"`)
- `seed.py`: company (name, address with TRN, phone, logo), branch KC33 Khalifa City 08:00-23:00, roles Supervisor
  (discount 25%) and Cashier (10%), users admin/supervisor/cashier @comfort.ae (passwords generated, sent to the owner
  privately), price list import from the CleanCloud export (4 services, 132 items, Walk-in + Online lists).
- `driver.py`: Driver role (orders view/print, collection, customers view, payments) + driver@comfort.ae.
- `catview.py`: org-wide read-only "Catalogue viewer" role for Supervisor and Cashier. Needed because catalogue
  APIs use `menu_permission` (organisation-wide roles only), so branch roles got 403 on Items/Prices.
- `tidy.py`: removed the test order/customer, reset KC33 numbering, service order Wash, Dry Cleaning, Pressed, Repairs.
- `../delivery_charge.py`: the "Delivery charge" catalogue item that the Delivery / Pickup switch uses.
- `../custom_item.py` (PR #2): the "Custom item" catalogue item that "+ Custom item" uses.

Other one-off data fixes were run on the box after go-live and are part of the live data, not of this folder: role
permissions (Cashier same as Supervisor, no Administration menu), receipt footer, company and branch address, orders
renumbered from 3001, "Delivery charge" with 0 pieces, measured items (carpet, curtain) priced per m². A fresh install
would need them again; a restore of the live backup already has them.

## Front-end changes in this branch
- Comfort logo in sidebar and login, favicon, page title "Comfort Plus Laundry".
- Receipt: "Tax Invoice" heading (UAE FTA).
- New order: service tabs wrap with `h-auto` so "Pressed / Ironed" and "Repairs" show as real tabs.

## Suggested follow-ups for the code
1. Catalogue read access for branch roles (instead of the extra org role).
2. Full audit-log screen for the admin (who changed what, when).
3. Driver screens (pickup/delivery list).
4. TRN as its own company field on the receipt (now part of the address).
5. A named Cloudflare tunnel with a fixed address for live and for the test site (quick-tunnel addresses change on restart).
