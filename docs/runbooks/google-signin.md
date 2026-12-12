# Owner sign-in with Google: setup

For Salman. About 15 minutes in Google Cloud Console, then four lines in each server's env file.
Until this is done nothing changes: the login page shows no Google button and staff log in as before.

## What you get

- The login page shows **Owner: Sign in with Google** under the normal form.
- Only Google accounts on the owner list get in. The list starts with the address(es) you put in
  `OWNER_GOOGLE_EMAILS`; after that the owner changes it in the app (sidebar: Owner > Owner access).
- Staff keep their email and password login. The shop's own accounts (Admin, Supervisor, Cashier, Driver) are
  unchanged and separate from the boss's Google account.
- The first Google sign-in creates a separate user for the boss with the **Owner** role (every permission). It does
  not turn the shop's "Admin" account into an owner. Only Owner-role users see the Owner section (Owner access,
  Users & passwords).

## Part 1: Google Cloud Console (once)

Use a Google account the business controls and will keep (not a personal account of a staff member).

1. Open <https://console.cloud.google.com/> and create a project, for example `Comfort Plus Laundry`.
2. Open **Google Auth Platform** (older screens call it "APIs & Services > OAuth consent screen") and press **Get started**.
   - **App name**: `Comfort Plus Laundry`. **User support email**: your address.
   - **Audience**: choose **External**. ("Internal" exists only for a Google Workspace organisation and would
     lock out normal Gmail accounts, which is what the owner uses.)
   - **Contact email**: your address. Accept the policy and create.
3. **Audience** page: press **Publish app** so the status is **In production**.
   The app only asks for name and email (`openid`, `email`, `profile`), so Google does not ask for a verification review.
   If you leave it on **Testing** instead, every owner address must also be added there under "Test users",
   or Google blocks that person before our app is even asked.
4. **Clients** page: **Create client**.
   - **Application type**: Web application. **Name**: `Laundry app`.
   - **Authorised JavaScript origins**: leave empty (the sign-in runs on our server).
   - **Authorised redirect URIs**: add one line per site, exactly like this (https, the trailing slash matters):
     - `https://test.comfortlaundry.com/api/auth/google/callback/` (the test site, permanent address)
     - `https://app.comfortlaundry.com/api/auth/google/callback/` (the live app)
     - Only if a copy still runs on a temporary Cloudflare address:
       `https://<current-name>.trycloudflare.com/api/auth/google/callback/`.
       Google allows no wildcards, and a quick-tunnel address changes when the tunnel restarts, so this line
       (and that server's env var below) must be updated each time. Delete it once that copy is gone.
5. Press **Create**. Copy the **Client ID** and the **Client secret** straight into your password manager.
   The secret is shown in full only now. Never put it in Git, chat or email.

## Part 2: each server

In the env file that the api container already uses (the root-only file, mode 0600), add:

```
GOOGLE_OAUTH_CLIENT_ID=<client id from step 5>
GOOGLE_OAUTH_CLIENT_SECRET=<client secret from step 5>
GOOGLE_OAUTH_REDIRECT_URI=https://<this site's own address>/api/auth/google/callback/
OWNER_GOOGLE_EMAILS=<the owner's Google address>
```

- `GOOGLE_OAUTH_REDIRECT_URI` is different on each server and must be one of the lines from step 4, letter for letter:
  `https://test.comfortlaundry.com/api/auth/google/callback/` on the test site,
  `https://app.comfortlaundry.com/api/auth/google/callback/` on the live app.
- `OWNER_GOOGLE_EMAILS` takes several addresses separated by commas. It is read **once**, the first time someone
  uses Google sign-in or opens Owner access. Later changes to this line do nothing; use the Owner access page.
  (It is also ignored if an owner has already added an address on that page before this line was set.)
- The test site's database is refreshed from the live backup every night, so its owner list follows the live one
  after the first refresh.
- If any of the first three is missing, Google sign-in stays switched off (the button is hidden and the
  sign-in addresses answer "503 not set up"). The app runs normally.

Then, as for every update of this app:

1. Install the Python packages (this change adds `cryptography`): `pip install -r requirements.txt` in the venv.
2. **Back up first, then migrate.** Take a full database dump: `pg_dump -Fc -f before-google-signin.dump <database>`,
   check it with `pg_restore --list before-google-signin.dump`, and keep it off the server. Then run
   `python manage.py migrate`. It adds three new tables (`owner_google_emails`, `owner_google_email_links` and
   `audit_log`) and new columns on `users` (`token_version`, which starts at 0 for everyone, so nobody is logged out;
   `google_only`; `google_email`).
3. Restart the api container and rebuild the front end.

## Part 3: check

1. Open the login page: the Google button is there.
2. Sign in with the owner's Google account: you land on the dashboard, and the sidebar has an **Owner** section.
3. Sign in with a Google account that is not on the list: the login page says it is not on the owner list.
4. Staff password login still works.

## If something goes wrong

| What you see | Cause | Fix |
|---|---|---|
| No Google button | One of the three `GOOGLE_OAUTH_*` lines is missing, or the api was not restarted | Check the env file, restart |
| Google page "Error 400: redirect_uri_mismatch" | `GOOGLE_OAUTH_REDIRECT_URI` is not in the list of step 4, letter for letter | Fix either side; Google can take a few minutes |
| Google page "Access blocked" | App still on "Testing" and this address is not a test user | Step 3 |
| Back on the login page: "not on the owner list" | The address is not in the list | Owner access page (or `OWNER_GOOGLE_EMAILS` before first use) |
| Back on the login page: "did not finish" | Cancelled, took over 10 minutes, or the server could not reach Google | Try again; then look at the api log for "Google sign-in failed" |
| Back on the login page: "belongs to a staff account" | A staff user already has this email | Use another Google address, or change the staff user's email |
| Back on the login page: "cannot confirm this address" (`not_authoritative`) | First sign-in with an address that is not Gmail/Googlemail and has no matching Google Workspace domain | Use the owner's Gmail address, or a Workspace address of your own domain. Nothing is created and the refusal is in the audit log |
| Back on the login page: "a different Google account" | Someone else's Google account now shows this email, or the person made a new Google account with the same address. The first Google account that signed in with a listed email is the only one accepted for it | If the new account is really theirs: an owner removes the email on Owner access and adds it again, then switches their user on in Users |
| Back on the login page: "... an account that is switched off" | The email was taken off the list earlier (that switches a Google-only account off), or the user was switched off on the Users page | An owner opens Users, edits that user and switches it on. Putting the email back on the list does not do this by itself |

**Rollback is switching it off**: remove the three `GOOGLE_OAUTH_*` lines and restart. Nothing is deleted; the owner
list and the audit log stay in the database. Owner accounts made by Google sign-in have no password, so make sure
another owner can still log in first.
**Rolling the database back means restoring the full dump into a fresh database, never reversing the migration.**
Do **not** run `migrate accounts 0002`: it drops the three new tables with their history, and the new `users` columns
(the Google-only flags, the session versions, the email links). Do **not** run `pg_restore --clean` on the migrated
database either: the dump has none of the new tables, so they would stay, and their links to `users` can block the restore.
If the update must be undone:

1. Stop the api. Take a checked dump of the current (migrated) state first, so nothing is lost for good:
   `pg_dump -Fc -f after-failed-update.dump <database>` and `pg_restore --list after-failed-update.dump`.
2. Create a new, empty database (for example `<database>_restored`) and restore the pre-migration dump into it:
   `createdb <database>_restored`, then `pg_restore --no-owner -d <database>_restored before-google-signin.dump`.
3. Check it before switching: `psql <database>_restored` and look at `\dt` (no `owner_google_emails`,
   `owner_google_email_links` or `audit_log`) and `select count(*) from users;` against what you expect.
4. Switch over: point the api's database setting at `<database>_restored` (or rename the databases: the old one to
   `<database>_failed`, the new one to `<database>`), put the previous release back, start the api, log in.
5. Keep `<database>_failed` and both dumps until the next good backup has run.

Everything written after the first dump (shop orders too) is missing from the restored database, so do this only straight
after a failed update; when the app itself is healthy, switch Google sign-in off instead (above).
To rotate the secret: Clients page > the client > add a new secret, put it in the env files, restart, delete the old one.

## How it works (short)

Rules and reasons: `docs/decisions/0003-owner-google-sign-in.md`. Code: `api/accounts/google.py` (talking to Google),
`api/accounts/owner_access.py` (who gets in, which account).
