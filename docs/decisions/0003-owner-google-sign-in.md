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

**Accounts (decided by the owner, 12 Dec 2026).** The shop keeps its own accounts (Admin, Supervisor, Cashier,
Driver) with email and password. The boss's Google account is a separate user, not the shop's Admin account: it
gets every permission through the Owner role, and only Owner-role users reach the owner pages (Owner access,
Users & passwords). The existing "Admin" account is not assumed to be the owner. Splitting the roles further is
a later change and is not part of this one.

**Who gets in** (`api/accounts/owner_access.py`).
- The list is the table `owner_google_emails`. `OWNER_GOOGLE_EMAILS` (env) is copied into it once, on first use,
  under a database lock so two first requests cannot both do it; not at all if an owner already started the list
  by hand. The real address is only ever in the env file and the database.
- Each entry is tied to one Google account. The first successful sign-in with a listed email stores that
  account's Google id (`sub`) on the entry; afterwards a different Google account that shows the same email is
  refused and logged. An email address can pass to another person, the id cannot. Removing the entry and adding
  it again clears the id, so an owner can deliberately let a new Google account take the email.
- The first sign-in, which stores the Google id, needs more than `email_verified: true`. For an address from
  another provider Google's claim can outlive a change of mailbox owner, so it is accepted only for a Gmail or
  Googlemail address (Google runs the mailbox), or when the token's hosted domain (`hd`, Google Workspace)
  equals the address's domain. Anything else is refused and logged. Once the id is stored, the id is what counts.
- One owner user per Google email, for all branches. First sign-in creates the user with the Owner role and no
  password, so Google is its only way in.
- If a user with that email already exists: an active owner is used as is; a staff account or a switched-off
  account is refused. Being on the list never gives the Owner role to an existing account.
- The entry also remembers the user who signed in through it, so it follows that account even if the user's
  email is changed later on the Users page.
- Every email a user signed in through is kept in `owner_google_email_links`, which outlives the entry. Removing
  an email and adding it again, also after the user's own email was changed and for each address the same user
  was listed under, finds the same user (still switched off until an owner switches it on) and never creates a
  second owner. The Owner access page's "switched off" mark uses the same lookup as sign-in.
- The account the first sign-in creates is Google-only (`users.google_only`): password login is refused for it,
  and no password can be set for it on the Users page, in "change password" or by the owner reset. Owners that
  already had a password are not Google-only (the rollout exception below).
- Removing an email ends every session of that account at once (see "Ending sessions").
  An account that can only use Google is also switched off. Adding the email again does **not** switch it back
  on: an owner does that on the Users page. So the list alone can never revive an account that was switched off
  for another reason. A staff account whose email was listed by mistake is not touched.
- A sign-in and a removal of the same email lock the same list row; the sign-in keeps it until its login tokens
  exist. Whichever is first, the other waits, so nobody keeps a session after their email was removed.
- An owner cannot remove the Google account they are signed in with (no self lock-out).
- Every seed, add, remove, first account, sign-in and refused or failed sign-in is a row in `audit_log`
  (who, when, what, and why it was refused). Codes and tokens from Google are never stored.

**Ending sessions.** Every user has a token version (`users.token_version`); each access and refresh token
carries the version it was made with (`tv`) and every request compares the two. `revoke_all_sessions` raises the
version and blacklists the refresh tokens, so tokens already handed out stop at the next request instead of
living out their 15 minutes. It is the one place that ends sessions, so this now holds for every existing use
too: removal from the owner list, switching a user off, deleting a user, a password set by someone else, and
"change password" (other devices). Switching a user on again does not bring old tokens back, and an edit of the user
saves only the fields it changes, so it cannot write an older version back. Tokens issued
before this change have no `tv` and count as version 0, so the update itself logs nobody out.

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
- **Rollout exception, approved by the owner pending his decision:** existing owner accounts that have a
  password can still log in with it. Salman will decide what happens to them when he sets up Google. This change
  removes no login, so nobody is locked out before Google sign-in is proven on the live site. Making the owner
  truly Google-only means switching those passwords off afterwards, in a separate, tested change.
- Rollback is switching the feature off in the env file. Reversing migration `accounts/0003` would drop the list
  and the audit history, so it is not a rollback step (`docs/runbooks/google-signin.md`).
- If every listed Google account is lost, recovery needs server access (`manage.py create_owner`, or a row in
  `owner_google_emails`).
- The audit log has no screen yet; it is read from the database. A screen is a follow-up.
- `cryptography` is a compiled package: installs use the published wheels (Python 3.12, Linux and Windows).
