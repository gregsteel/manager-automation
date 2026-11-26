# Payroll (Manager has no lodgement)

Manager can calculate and record pay runs in the ledger, but it has no
built-in feature for lodging payroll data with a tax authority — plan as
though that will never ship in Manager. Whether and how that lodgement is
mandatory, and for which employers, is jurisdiction-specific.

Instance cutover status belongs in the project's `docs/PAYROLL.md` — not here.

Country-specific payroll/compliance detail (lodgement scheme, mandatory
concurrent-super-style rules, low-cost lodgement tools, migration
checklist): [reference/tax-au.md § STP](tax-au.md#stp-manager-has-no-lodgement)
for Australia. Migrating for a different country? Add the equivalent
section to your own `reference/tax-<country>.md` and link it here.

## General options (any jurisdiction)

### A. External payroll/lodgement product beside Manager (typical)

Run pay + statutory lodgement in a dedicated payroll app or bureau; post
the payroll journal into Manager. Before relying on any option, confirm:
the lodgement scheme/tier it covers, whether it handles any upcoming
regulatory change (e.g. a shift to paying statutory contributions
concurrently with wages rather than periodically), its export/integration
path into Manager (report/CSV/API), and run one parallel pay run against
the old system to reconcile gross pay, withholding, and any statutory
contribution to the cent.

### B. Keep the old system for payroll only

Lowest risk, but it isn't fully retired. A reasonable fallback if option A
proves painful mid-year.

### C. A registered agent/bureau runs payroll

Higher cost; removes compliance burden from the business owner.

### D. Restructure how owners are paid instead of running payroll

Tax structuring (director's fees, dividends, drawings) is an accountant's
decision, not a migration shortcut — get advice before assuming this
avoids payroll compliance entirely.

## Employee clearing account (builtin liability control)

Enabling the Employees tab activates Manager's **Employee clearing
account**. It is a **liability control account** with per-employee
subaccounts — the same class of object as builtin AR/AP, not an ordinary
chart row. It can be renamed and given a Code; it cannot be deleted while
the Employees tab is on.

A payslip credits **net pay** here (what the business still owes the
employee). A later Payment from the bank debiting this account (with the
employee tagged) clears it. Deductions and employer contributions do
**not** land here — they post to whatever ordinary liability accounts the
Payslip Deduction / Contribution items are mapped to (PAYGW, super
payable, etc.). This account is not an expense.

If native payslips are in use, post net pay to this builtin. A chart
lookalike will accept journal lines but will not clear per-employee
payslip balances — same failure shape as seeding a duplicate AP/AR
account. Businesses that never issue Manager payslips (external payroll
product, journals only) do not need the control; an ordinary liability
chart account is enough for the ledger.

The liability classification is the economically correct one: unpaid net
wages are a present obligation. A credit balance on this account is a
normal payable. A debit balance means the employee has been paid in
advance (or overpaid).

## Migration impact

- **History is unaffected only for pay runs the old system paid straight
  from the real bank account** — those migrate fine as ordinary journals.
  Check what net pay was credited to in the old system before assuming
  that's true for every historical pay run: a system that routed net pay
  through its own clearing/suspense account (a common pattern once
  batched/electronic payment or STP-style reporting is in use — e.g.
  MYOB's Electronic Clearing Account) is a different case. Migrating those
  as a plain journal against whatever chart account that clearing code was
  seeded to is wrong — it lands on a chart lookalike, not the builtin, so
  it can't clear per-employee payslip balances (same failure shape noted
  above). Build a native Manager Payslip for each such pay run instead, so
  net pay lands on the builtin Employee clearing account. See the
  migration skill's own reference docs (e.g.
  `myob-to-manager-migration/SKILL.md`'s Electronic Clearing Account note)
  for the source-system-specific detection and correction steps.
- **Only the forward process is guaranteed to need solving regardless of
  history**, from the first pay run after cutover.
- **Do not cut payroll over mid-year.** Year-to-date figures should start
  clean at the start of a financial year.
- Export payroll registers, leave balances, payment summaries, and any
  lodgement finalisation records from the old system **before**
  cancelling it.

**Until a parallel pay run reconciles (and the project's payroll checklist
is done), do not cancel the old system** — regardless of ledger migration
quality.
