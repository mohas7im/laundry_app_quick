# Code audit, 2026-12-09 (main @ a6ffd28)

Reviewer: ChatGPT (Codex, read-only). Spot-check: Claude.
Baseline the same day, run on `a6ffd28` (the only later commit on main, `1f29db1`, adds docs and CI only, so the findings still apply): 131 backend tests pass, `check` clean, no missing migrations, oxlint 0 errors (15 warnings), build OK.

## Claude spot-check

- Issue 1, payment part confirmed (refund and settlement parts still to verify with a failing test): `PaymentSerializer.validate` compares the amount with `order.balance` before `save()` locks the order with `select_for_update()`, and `save()` does not re-check. Two counters paying at once can over-pay.
- Issues 3 and 6 confirmed by reading `customers/serializers.py` (discount up to 100 %, no separate permission) and `orders/approval.py` (no attempt limit on PINs).
- The rest are plausible from the code and go on the cleanup list to be confirmed with a failing test before each fix.

## Plan

1. Money races (issues 1, 2, 5): validate under the lock, with PostgreSQL concurrency tests. Highest priority.
2. Permissions (3, 4, 6, 8): standing discount permission, branch-scoped settlement, PIN attempt limit, CSRF on session endpoints.
3. Reporting and display (7, 9, 10). For issue 10 the counter will show a quote calculated by the server (`orders/pricing.py`), not a second calculation in the client, with a test that quote and saved amount agree at the half-fils boundary.
4. Structure: split `new-order-page.tsx`, one `PAID_NOW`, import-order fixes in a separate PR.

Each item is its own small PR through CI and review. Every money or permission fix (including CSRF and PIN limits), and anything that changes what staff see, needs the owner's OK before work starts (as in TEAM-WORKFLOW.md).

---

## ChatGPT audit (as delivered)

Note: for issue 10 the "client-side arithmetic" suggestion below is superseded by the plan above: `orders/pricing.py` stays the only pricing implementation, with the AED 1.01 regression case checked for both the quote and the saved order.
## 1. Verdict

Yes. A junior developer can follow the Django domain apps and React feature folders. `api/orders/pricing.py` is particularly clear about how prices, discounts, and inclusive VAT are calculated. The hardest part to maintain is the path from validation to a committed sale. Several checks use an order’s state before locking it, so two individually valid requests can produce an invalid balance. I would keep the architecture, fix the money races first, and address branch isolation before opening branch two. This was a read-only review using your verified test and build baseline.

## 2. Top 10 issues, ranked by risk

1. **Payments can exceed the balance, and refunds can exceed receipts (M).** `api/orders/payments.py:66–101` checks amounts before locking the order. Two cashiers can both pass validation against the same balance. Settlement also returns success with money unallocated if the debt changes (`:111–129`). Validate under lock and roll back unless the full tender is allocated.

2. **Collection can record payment twice (M).** `api/orders/workflow.py:114–155` loads ready orders before the transaction and later writes their cached balances. Concurrent handovers can insert two payment rows while `paid_amount` reflects only one. Lock selected orders in stable order, then check readiness and recalculate the amount due. Apply the same discipline to edits and cancellations in `api/orders/serializers.py:369–423`.

3. **Customer maintenance bypasses discount approval (S).** `api/customers/serializers.py:26–38` lets customer creators and editors set a standing discount up to 100%. `api/orders/serializers.py:159–164` treats it as preapproved. A cashier with customer-maintenance rights can exceed their discount limit. Require separate authority to set standing discounts or contract price lists.

4. **Branch payment rights reach other branches’ orders (M).** `api/orders/views.py:385–405` checks permission only at the active branch. `api/orders/payments.py:47–50` retrieves every unpaid order for the customer. Sharing the customer directory is intentional, but branch staff can also read another branch’s order details and settle its debts by card. Scope balances and allocations to the active branch, or grant explicit cross-branch collection authority and record the receiving branch.

5. **Cash-up can close before an incoming payment is counted (M).** `api/orders/payments.py:26–37` reads an open shift without locking it. `api/cashier/views.py:68–77` can freeze expected cash before that payment posts. Concurrent closes can also overwrite the count. Lock the open shift in both paths and recheck its status under lock.

6. **Approval PIN attempts are unlimited (S).** `api/orders/approval.py:52–67` verifies PINs for sensitive changes. `api/accounts/pins.py` accepts four digits, and `api/config/settings.py` configures only login throttling. Rate-limit failed approvals per operator and terminal, and audit failures.

7. **Switching branches can leave the old branch on screen (M).** `client/src/lib/auth/auth-slice.ts:42` invalidates RTK Query tags, while `client/src/features/orders/pages/production-page.tsx:57` loads independently through `useRecords`. The branch label can change over the previous board. Key operational screens by branch ID and explicitly handle unsaved counter drafts on switch.

8. **Cookie session endpoints skip CSRF checks (S).** Login, refresh, and logout disable authentication in `api/accounts/views.py:64–86,131–138`, bypassing the CSRF check in `api/accounts/authentication.py`. Login can establish an unintended staff session. Enforce CSRF on these POSTs and send the token from `client/src/lib/auth/session.ts` during refresh.

9. **Prior-day sales and VAT can change silently (M).** `api/reports/queries.py:36–59` groups by creation date using current totals and cancellation status. Tomorrow’s edit or cancellation changes yesterday’s report. For reproducible closeouts, snapshot closed days or record dated adjustments.

10. **The counter can quote one fil too little (S).** At AED 1/kg, 1.005 kg displays AED 1.00 through `client/src/features/orders/lib/pricing.ts:18–20`. `api/orders/pricing.py:50–52` correctly saves AED 1.01. Use scaled-integer quantity arithmetic and shared rounding fixtures.

## 3. Structure and duplication

The largest source files are `client/src/features/orders/pages/new-order-page.tsx` (1,016 lines), `client/src/components/ui/sidebar.tsx` (723), and `api/orders/serializers.py` (556). The counter page mixes cart state, pricing previews, approvals, and submission. Split it along those responsibilities. `PAID_NOW` is duplicated across `api/orders/{payments,workflow,serializers}.py`. Naming largely follows shop terminology. `client/src/components/ui/breadcrumb.tsx` and `toggle-group.tsx` have no application consumers and pose little maintenance risk.

## 4. Test gaps

Prioritize PostgreSQL concurrency tests in `api/cashier/tests.py` and `api/orders/test_workflow.py`. Assert that payment rows reconcile with `paid_amount` and closed drawers. Add two-branch settlement tests, customer-discount authorization tests in `api/orders/test_counter.py`, and a closed-day cancellation case in `api/reports/tests.py`. `client/package.json` has no test script. Start with branch switching on an open board and client/server rounding parity.

## 5. Quick wins and things to leave alone

Consolidate `PAID_NOW`, remove the repeated serializer fields in `api/orders/serializers.py:550–555`, and apply import-order fixes separately. Keep the server’s Decimal VAT calculation, branch order counter, and domain-app boundaries. The transaction fixes deserve priority over lint cleanup.