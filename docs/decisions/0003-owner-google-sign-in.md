# 0003 Owner sign-in with Google

Date: 2026-12-11
Status: accepted (owner: Salman decided the rules on 11 Dec 2026; the build choices below are the author's, open to review)

## Context

The owner should not have a password for the owner dashboard that can be guessed, shared or forgotten.
Salman decided: the owner signs in with Google only, limited to a list of Google accounts that starts with
the owner's own address and that owners can change in the app. Staff keep email and password.

## Decision

**Flow.** Google's OpenID Connect authorization code flow with PKCE, run by our server
(`api/accounts/google.py`). `state`, `nonce` and the PKCE verifier of one attempt live in a signed, HttpOnly
cookie for 10 minutes; the callback checks `state`, swaps the code for an ID token server to server, and checks
the token's signature, issuer, audience, expiry and nonce. Only `email_verified: true` is accepted.
On success the app sets its normal login cookies, so everything after sign-in is unchanged.

**Who gets in** (`api/accounts/owner_access.py`).
- The list is the table `owner_google_emails`. `OWNER_GOOGLE_EMAILS` (env) is copied into it once, on first use.
  The real address is only ever in the env file and the database.
- One owner user per Google email, for all branches. First sign-in creates the user with the Owner role and no
  password, so Google is its only way in.
- If a user with that email already exists: an active owner is used as is; a staff account or a switched-off
  account is refused. Being on the list never gives the Owner role to an existing account.
- Removing an email ends that user's sessions. An account that can only use Google is also switched off, which
  stops its current access token at once; adding the email again switches it back on.
- An owner cannot remove the Google account they are signed in with (no self lock-out).
- Every seed, add, remove, first-account, sign-in and refused sign-in is a row in `audit_log` (who, when, what).

**Library.** PyJWT (already in `requirements.txt` through simplejwt) verifies Google's signature with
`cryptography`, the one new dependency (plus its own `cffi` and `pycparser`). Considered:
- Authlib: does the whole flow, but its Django client keeps state in server sessions, which this API does not use
  for login, and it is a larger new surface.
- google-auth: verification only, and it brings `requests` and four more packages for the same check.
The parts written here are a redirect URL, one HTTPS POST (standard library) and the cookie; no crypto is hand-made.

**Menu.** The owner's pages are a fixed "Owner" section in the sidebar, shown when `is_owner` is true, instead
of rows in the `menus` table. A database menu creates permissions that any role can be given on the Permissions
page; these pages must stay with the owner. The API checks the Owner role (`IsOwner`, from the database) on every call.

**Not configured.** Without the three `GOOGLE_OAUTH_*` settings the button is hidden and the sign-in endpoints
answer 503 `NOT_CONFIGURED`.

## Consequences

- Owner access now depends on Google being reachable and on the owner keeping that Google account safe
  (2-step verification on it is strongly advised).
- Existing owner accounts with a password keep working until the owner decides otherwise; this change does
  not remove any login.
- If every listed Google account is lost, recovery needs server access (`manage.py create_owner`, or a row in
  `owner_google_emails`).
- The audit log has no screen yet; it is read from the database. A screen is a follow-up.
- `cryptography` is a compiled package: installs use the published wheels (Python 3.12, Linux and Windows).
