# Review checklist (for the reviewer model)

Review the PR diff against the requirements in the PR description **before** reading the author's reasoning.
Answer with a verdict line first: `VERDICT: APPROVE`, `VERDICT: CHANGES` or `VERDICT: BLOCK`, then findings.
Each finding: severity (blocker / should-fix / nit), file:line, what is wrong, a concrete fix.

## Always check

1. **Does it do what the PR says, and nothing else?** Unrelated changes → ask to split.
2. **Business rules**: money and VAT with Decimal, rounded once in the defined place; totals computed on the server; discounts within limits; reasons recorded where required.
3. **Branch isolation and permissions**: every new/changed endpoint filters by branch and declares a permission. Could a user of another branch read or change this?
4. **Data safety**: migrations reversible or with a recovery note; no deletes of financial rows; history kept.
5. **Input validation** on the server; no trust in client totals or roles.
6. **Tests**: new behaviour and each fixed bug covered; edge cases (zero, negative, rounding, empty, duplicate submit, concurrent edit).
7. **Patterns**: follows STANDARDS.md (business logic out of views, shared error format, shared UI parts). No new library or pattern without a decision note.
8. **Size and clarity**: could a junior developer follow it? Dead code, duplication, over-engineering?
9. **Security**: no secrets, no customer data, no unsafe raw SQL, no open endpoint.
10. **UI** (if changed): loading/error/empty states, 2-decimal AED, plain labels.

`BLOCK` only for: wrong money/VAT, broken branch isolation or permissions, data loss risk, secret or customer data in the diff, failing gate bypassed.
Do not pad: if the PR is fine, say APPROVE with one line.
