# Runbook: email (codes for owner verification and forgot password)

The app sends two kinds of email, both a plain text message with a 6-digit code:

| Email | When | Goes to |
|---|---|---|
| Verify your email | An owner without a verified email presses "Send code" | The address the owner typed (pre-filled with the first address in `OWNER_GOOGLE_EMAILS`) |
| Password reset code | Anyone presses "Forgot your password?" on the login page | The **owner's** verified email, never the person who asked. The email names the account that asked. |

Where a reset code goes (`api/accounts/codes.py`, `reset_recipients`):

1. The account is an owner with a verified email: that address.
2. Any other account: the verified email of every active owner.
3. No active owner has a verified email: the request returns the usual response and records `no_owner_inbox` in the audit log. No code is sent.

The person asking gets the same answer whether or not the account exists. The owner gives the code to the person only if they approve the reset.

## Settings (environment variables)

| Variable | Example | Notes |
|---|---|---|
| `EMAIL_HOST` | `smtp-relay.brevo.com` | Unset or empty: emails are printed to the server console (development, tests). Nothing is sent. |
| `EMAIL_PORT` | `587` | |
| `EMAIL_USE_TLS` | `True` | `True` for port 587 (STARTTLS). |
| `EMAIL_HOST_USER` | (Brevo SMTP login) | Secret-ish: set on the server only. |
| `EMAIL_HOST_PASSWORD` | (Brevo SMTP key) | Secret: set on the server only, never in the repo. |
| `DEFAULT_FROM_EMAIL` | `Comfort Plus Laundry <no-reply@notify.comfortlaundry.com>` | Must be a sender verified in Brevo. |
| `OWNER_GOOGLE_EMAILS` | `owner@gmail.com` | Comma-separated. The first address pre-fills the verification form. |

Placeholders are in `api/.env.example`. Real values live in the server environment only.

## Production (Brevo)

1. In Brevo, verify the sending domain `notify.comfortlaundry.com` (SPF, DKIM, DMARC records) and the sender `no-reply@notify.comfortlaundry.com`.
2. Create an SMTP key (Brevo: SMTP & API > SMTP). The login is the SMTP login shown there, not the account email.
3. Set the variables above on the server and restart the API.

## Check it works

1. Open the login page, press "Forgot your password?", enter an account, press "Send code to the owner".
2. The code should arrive within a minute at the owner's address (check spam the first time).
3. If nothing arrives: look at the API log for `Sending "..." failed` (SMTP refused or unreachable; the code itself is never logged) and the Brevo "Transactional > Logs" page.

## Limits and safety

- A code is stored only as an HMAC (never the code), lives 10 minutes, works once and dies after 5 wrong tries.
- At most 5 codes per account per kind per hour, plus a per-IP throttle (`code_request` 10/hour, `code_try` 30/hour in `settings.py`).
- A successful reset sets the new password (it must pass the normal password rules), ends every session of that account (token version up, refresh tokens blacklisted) and writes an audit record.
- A Google-only owner has no password, so no reset code is sent for them.
