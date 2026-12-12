# Changelog

Plain-language notes for the owner, newest first. One block per go-live.

## Unreleased
- Owner dashboard: Home, Sales, Customers, and Money tabs now show live shop figures in the approved Comfort+ design. The owner menu opens the normal shop view, access settings, and user passwords.
- Users & passwords (owner only): a new page in the Owner section where the owner sets a new password for any user (Admin, Supervisor, Cashier, Driver, anyone), for example when someone forgot theirs. That person is logged out everywhere and logs in with the new password. The password is never shown again, and each reset is recorded with who did it and when (never the password itself). An owner who signs in with Google has no password to set.
- Owner sign-in with Google: once it is set up on the server, the login page has an "Owner: Sign in with Google" button. Only Google accounts on the owner list get in; the list starts with the owner's own address. A new "Owner access" page (owner only) lets the owner add or remove other Google accounts, and every change is recorded with who did it and when. Staff log in with email and password as before. Setup steps: `docs/runbooks/google-signin.md`.
- Customers can be marked as Individual or Company (new choice on the customer form; existing customers stay Individual). Staff choose it when adding a customer; afterwards only the owner or a supervisor can change it.
- Owner reports, first step (figures only, no new screen yet): sales today / this week / this month, each next to the same stretch of time in the period before (for example today until now against last week's same day until the same hour), money still owed (company and individual, by age, and orders taken away unpaid), new, lapsed and top customers, and what is in the shop now. Only the owner can open them.
- Team tooling: automatic security checks on every change (known problems in the software we depend on, unsafe code patterns), weekly update suggestions for that software, and three written review rules (permissions, database changes, money). Nothing changes for staff.
- Team setup: written code rules, automatic checks on every change, ChatGPT review of every change. Nothing changes for staff.
