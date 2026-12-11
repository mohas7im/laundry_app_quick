# Owner sign-in with Google: setup

For Salman. About 15 minutes in Google Cloud Console, then four lines in each server's env file.
Until this is done nothing changes: the login page shows no Google button and staff log in as before.

## What you get

- The login page shows **Owner: Sign in with Google** under the normal form.
- Only Google accounts on the owner list get in. The list starts with the address(es) you put in
  `OWNER_GOOGLE_EMAILS`; after that the owner changes it in the app (sidebar: Owner > Owner access).
- Staff keep their email and password login.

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
     - `https://test.comfortlaundry.com/api/auth/google/callback/`
     - `https://app.comfortlaundry.com/api/auth/google/callback/`
     - `https://<current-name>.trycloudflare.com/api/auth/google/callback/` for the temporary test address.
       Google allows no wildcards, and a quick-tunnel address changes when the tunnel restarts:
       update this line (and the env var below) each time, and delete it when the fixed addresses are live.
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

- `GOOGLE_OAUTH_REDIRECT_URI` is different on each server and must be one of the lines from step 4, letter for letter.
- `OWNER_GOOGLE_EMAILS` takes several addresses separated by commas. It is read **once**, the first time someone
  uses Google sign-in or opens Owner access. Later changes to this line do nothing; use the Owner access page.
- If any of the first three is missing, Google sign-in stays switched off (the button is hidden and the
  sign-in addresses answer "503 not set up"). The app runs normally.

Then, as for every update of this app:

1. Install the Python packages (this change adds `cryptography`): `pip install -r requirements.txt` in the venv.
2. Run `python manage.py migrate` (adds two new tables: `owner_google_emails`, `audit_log`).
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

To switch it off: remove the three `GOOGLE_OAUTH_*` lines and restart. Owner accounts made by Google sign-in have
no password, so make sure another owner can still log in first.
To rotate the secret: Clients page > the client > add a new secret, put it in the env files, restart, delete the old one.

## How it works (short)

Rules and reasons: `docs/decisions/0003-owner-google-sign-in.md`. Code: `api/accounts/google.py` (talking to Google),
`api/accounts/owner_access.py` (who gets in, which account).
