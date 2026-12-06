# Comfort Plus Laundry — Hostinger VPS runbook

Decision (Dec 2026): Hostinger VPS **KVM 2** (2 vCPU, 8 GB, 100 GB NVMe), **India (Mumbai)**, Ubuntu 24.04 plain,
behind **Cloudflare** (DNS, HTTPS, Tunnel, R2 backups). Live = `app.<domain>`, test copy = `test.<domain>`.
Nothing on the server listens on the internet except SSH (key only); the app is reached only through the tunnel.

## Files
| File | What |
|---|---|
| docker-compose.yml | db + api + web + tunnel; run twice: project `comfort-live` and `comfort-test` |
| api.Dockerfile / web.Dockerfile / nginx.conf | images (React built inside the image) |
| prod_settings.py | hosts from `APP_HOSTS` in the env file |
| env/*.env.example | copy to `env/live.env`, `env/test.env` (chmod 600, never committed) |
| scripts/server-setup.sh | one-time hardening + Docker |
| scripts/backup.sh | nightly dump → R2, Telegram on failure |
| scripts/deploy.sh | dump, build, restart, health check, auto-rollback |
| scripts/migrate-from-box.sh | cut-over night: AI box → server, counts compared |

## 1. One-time setup (day 1)
1. Salman: buy KVM 2 (Mumbai, Ubuntu 24.04), add his SSH public key in the Hostinger panel, 2FA on the account.
2. Domain: record ALL existing DNS records (website, **MX / email**, TXT) → add the domain to Cloudflare → copy the records → change nameservers at the registrar. Check email still works.
3. Server: `bash scripts/server-setup.sh` (as root), then log in as `comfort` in a new window before closing the root one.
4. `git clone` the repo to `/srv/comfort/app`, `mkdir -p /srv/comfort/backups`.
5. Cloudflare Zero Trust → two tunnels: `comfort-live` → `http://web:80` on `app.<domain>`, `comfort-test` → `http://web:80` on `test.<domain>`. Tokens go into the env files.
6. Fill `env/live.env` and `env/test.env` (random secrets), then:
   `docker compose -p comfort-test --env-file env/test.env up -d --build` (same for live).
7. Backups: R2 bucket `comfort-backups` + API token → `rclone config` remote `r2`; `/etc/comfort-backup.env` (TG_TOKEN, TG_CHAT, chmod 600); cron `30 2 * * * /srv/comfort/app/deploy/hostinger/scripts/backup.sh`.
8. Uptime check on `https://app.<domain>` with a Telegram alert.

## 2. Test before moving (day 1–2)
- Restore a copy of today's box dump into **test**; log in as each role (admin, supervisor, cashier, driver).
- New order, payment with an open shift, delivery charge, edit, receipt print from the shop PC (kiosk shortcut pointed at test).
- Speed from the shop PC: pages open and orders save without a noticeable wait.
- Restore test: drop test DB, restore last night's R2 dump, app works.

## 3. Cut-over night (shop closed, 1–6 am)
1. All cash-up shifts closed; staff told.
2. On the AI box: `scripts/migrate-from-box.sh <server>` → must print **MATCH**.
3. Open `https://app.<domain>`: last invoice number continues the 3001 series, customers/orders present.
4. Counter PC kiosk shortcut → `chrome.exe --kiosk-printing --user-data-dir="C:\ComfortPOS" --app=https://app.<domain>/orders/new`; driver phones' bookmarks.
5. The old quick-tunnel link stays down (box containers stopped, not removed).

## 4. Staff check next morning (tick all)
- [ ] Logged in (same password) — admin, supervisor, cashier, driver
- [ ] Yesterday's orders visible with the right status and balance
- [ ] Customer search finds a regular customer
- [ ] New order → next invoice number in sequence
- [ ] Cash-up shift opens; cash payment taken
- [ ] Receipt prints directly, full width, logo shows

## 5. After 2 weeks of no problems
Stop the box stack for good (`docker stop hq-*`, keep the volume and dumps), keep a nightly copy of the R2 dump on the box/NAS.

## Rollback
- Bad deploy: `scripts/deploy.sh` rolls back by itself; by hand `docker image tag comfort-live-api:previous comfort-live-api:latest` (same for web) then `up -d --no-build`.
- Cut-over problem: `docker start hq-api hq-web` on the box and tell staff to use the old link.

## Costs
KVM 2 24-month term ~USD 9/month (~AED 33–35), renews at ~USD 15. Cloudflare: existing Workers Paid (USD 5) account; DNS/Tunnel/R2 within limits.
