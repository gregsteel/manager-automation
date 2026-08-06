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

## Migration impact

- **History is unaffected.** Past pay runs migrate as ordinary journals.
- **Only the forward process changes**, from the first pay run after cutover.
- **Do not cut payroll over mid-year.** Year-to-date figures should start
  clean at the start of a financial year.
- Export payroll registers, leave balances, payment summaries, and any
  lodgement finalisation records from the old system **before**
  cancelling it.

**Until a parallel pay run reconciles (and the project's payroll checklist
is done), do not cancel the old system** — regardless of ledger migration
quality.
