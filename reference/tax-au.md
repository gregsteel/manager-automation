# Country-specific: Australia (GST, ABN, BAS, PAYGW, FBT, Superannuation, STP)

This file holds every fact in the `manager-automation` skill that's
specific to **Australian** tax/compliance law or to Manager's "Australia"
localization extension — kept separate from the rest of the skill (and
from the sibling `myob-to-manager-migration` skill), which should stay
usable regardless of country. If you're adapting either skill for a
different jurisdiction, this is the file to replace: add your own
`reference/tax-<country>.md` (e.g. `tax-nz.md`, `tax-uk.md`, `tax-us.md`)
covering the equivalent concepts for your own tax system, and link it from
the same places this file is linked from (`SKILL.md`, `payroll.md`, and
`myob-to-manager-migration`'s `runbook.md`/`manager-import.md`).

MYOB Business Lite itself is an AU/NZ product, so exporting *from* it is
common ground regardless of your own country's tax rules — only the
compliance concepts below (GST rate/mechanics, ABN, BAS, PAYGW, FBT,
Superannuation, STP) are Australia-only.

## GST (Goods and Services Tax)

Australia's GST is a flat-rate (10% at time of writing) consumption tax.
MYOB commonly splits it across two Balance Sheet liability accounts —
`GST collected` (on sales) and `GST paid` (on purchases) — which need
periodic manual clearing at BAS time. **Manager doesn't need this split**:
its BAS/Tax Summary report is generated directly from each transaction
line's tax code, not from any GL account balance, so a single "Tax
payable" account nets sales (credit) and purchases (debit) automatically.
Default to consolidating a two-account GST split onto one Manager tax code
and one account when migrating — see
[tax-codes.md](tax-codes.md#manager-only-supports-one-target-gl-account-per-tax-code--adopt-that-design-dont-route-around-it)
for the consolidation pattern and the reasoning for why a two-code split
is rarely worth keeping.

**A tax code's name is not proof of its rate.** A code named "GST 10%" can
have its actual configured rate set to "Zero (0%)" in Settings → Tax
Codes — every invoice total/Balance due/AP/AR stays correct regardless (see
[tax-codes.md](tax-codes.md#a-tax-codes-name-is-not-proof-of-its-rate--verify-directly)
for the full detection/fix procedure). This isn't AU-specific as a Manager
behavior, but the concrete example ("GST 10%") is.

### The Australia tax-code checklist

Manager's **Settings → Extensions → Australia** localization extension
(applied once a business has Country = Australia — see "Country
localization" below) surfaces a **tax-code checklist**: a table of standard
AU GST codes (`GST 10%`, `GST 10% CAPEX`, `GST 10% Deferred`, `GST Free`,
`GST Free Import Export`, `GST on Imports`, `Input Taxed`), each flagged
Configured / Not present / **"Reporting categories not linked."** Treat
that third status as a distinct, worthwhile fix even for a code that
already exists with the right rate: it means the code's `ReportingCategory`
isn't wired up, so its transactions have correct *amounts* but are
miscategorized (or absent) in Tax Summary/BAS reporting. Confirmed via the
API that clicking the checklist's Create/Update button only populates
`ReportingCategory` (`Rate`/`Account` unchanged) — safe to apply to an
already-transacted code. Don't blanket-create every "Not present" row
though — only create codes matching the business's actual activity (e.g.
skip CAPEX/Deferred/Import-Export/Input-Taxed codes for a domestic
services business with none of that activity).

Confirmed safe to apply Country localization to an established business
mid-migration: per Manager's own docs, setting/changing Country does
**not** add or modify *existing* tax codes on its own — the checklist only
surfaces gaps for you to fix deliberately.

**Creating an AU tax-code-checklist code can retroactively auto-tag
existing untaxed invoice lines and route them to a new, separate
builtin-style account.** Confirmed creating "GST 10% CAPEX": two Purchase
Invoice lines that had been imported with no `TaxCode` at all (originally
MYOB's "CAP" tax code, a capital-purchase-specific GST code an earlier
migration step hadn't mapped) were automatically given the new `TaxCode`
the moment it was created — no manual edit needed. Its GST posted to a
new **uncoded "Tax payable" account** (same style as builtin AR/AP/RE), not
the plain "GST 10%" code's account — so if GST has been consolidated onto
one account (see the GST section above), a reconciliation must fold this
new account in too. Also: `GET /tax-code-form/<key>` for this new code
**does not return an `Account` field at all** (unlike an ordinary tax
code, which does) — so any exposure-detection logic that discovers a tax
code's target account via that field will silently miss it; it must be
added by name, not auto-discovered.

### Checking whether GST was on a historical, already-lodged BAS

When retroactively "finding" GST that was missing from a migration (e.g.
after fixing a missing-TaxCode bug), the authoritative source is the
actual lodged BAS (ATO Business Portal, or a BAS/tax agent's records) —
but MYOB's own bookkeeping often lets you verify this directly without
either, if the business recorded its quarterly ATO payment as its own
Bill (a common pattern: one Bill from "Australian Taxation Office" per
quarter/BAS cycle, with lines clearing whatever had accumulated in the
GST-collected/GST-paid accounts since the *previous* such Bill, often
combined with PAYG/FBT instalment lines into one net payable). To check a
specific transaction: find the two consecutive ATO Bills bracketing it in
time, sum every GST line dated in that window from the journal export, and
compare to the amount the later Bill actually cleared. A close match (a
few dollars/percent — ordinary timing/rounding noise) confirms the
transaction's GST was part of what got reported.

## A "BAS Clearing A/C [month]" account: annual GST/PAYGW zeroing, FBT excluded

A GST-registered business reporting quarterly may carry a liability
account named something like **"BAS Clearing A/C [month]."** It exists
because the BAS covering the year-end quarter (e.g. the June quarter for a
Jul–Jun income tax year) can't be paid until after the fiscal year closes,
but still needs to hit the books *as at* year-end. Where this pattern is
in use, a manually-entered journal at every year-end (distinct from MYOB's
automatic EOFY sweep — see the Retained Earnings section of
[live-trial-balance-computation.md](live-trial-balance-computation.md)) **zeros GST collected and
GST paid to exactly $0.00, and zeros PAYG Withholding Payable** (small
residuals of a few dollars are normal rounding noise), netting the total
into the BAS Clearing account as a single payable. That balance then
clears the following month via an ordinary journal/payment for the real
ATO BPAY amount. Don't assume this pattern applies — verify it by walking
cumulative account balances year-by-year across every
`journal_entries_FY*.xlsx` file (opening TB + each year's journal
activity); that's what confirms which accounts are meant to be zero at
every fiscal year-end and which aren't.

**Do not fold FBT Instalments (or an FBT Payable account) into this same
journal** — see the FBT section below for why.

**Pick one clearing mechanism, never both.** The ATO-Bill-per-quarter
pattern (above) and the year-end BAS-Clearing journal are two complete
ways to get the same June-quarter liability onto the balance sheet.
Using both on the same GST/PAYGW balances double-posts: the 30 June
journal already zeros `GST collected` / `GST paid` / `PAYGW payable`
into the clearing account, then the early-July ATO Bill coded to those
same accounts zeros them again (driving GST collected into a debit /
"receivable" hole) while the clearing account is left with a stale
credit that never sees the BPAY. The cash settlement of the Bill is
real; the leftover clearing-account balance is a paper provision, not
a second ATO payment.

The normal going-forward choice, once quarterly ATO Bills exist, is to
**stop the year-end BAS-Clearing journal**. At 30 June the remaining
GST/PAYGW balances *are* the unpaid June-quarter BAS. Raise the ATO
Bill when the BAS is lodged (date it 30 June if you want one "ATO
payable" AP line on the year-end TB; date it early July if you are
happy showing the liability as GST/PAYGW). Pay the Bill when BPAY
hits. No clearing account needed. If a stale clearing-account balance
remains from prior years, write it off against equity — do not recode
it through GST/PAYGW, which the Bill already cleared.

## ABN (Australian Business Number)

ABN is a **Country-localization-gated field**, not a standalone universal
one — see "Country localization" below for the general mechanism. Once
populated, it flows into invoice/report themes via `business.fields` (the
`/api4/view-v1` contract documented in
[custom-themes.md](custom-themes.md)) automatically, no template change
needed.

**Supplier-level ABN** uses a different storage shape than business-level
Custom Fields — confirmed via a live Supplier ABN import. A Supplier's own
form carries a plain `CustomFields` object keyed by the field definition's
own GUID (the "classic" shape), distinct from the newer typed-bucket
`CustomFields2` shape seen on other forms. Bulk-import recipe (backfilling
Supplier ABNs from a source export, matched by name):
1. Manually enter the value for **one** record via whichever UI surfaces
   the field (a Country-pack "Suppliers missing ABN"-style screen) — there
   is no way to discover the field's GUID except by seeing it appear in a
   live record after entering it by hand once.
2. `GET /supplier-form/<key>` on that record to read the exact GUID key
   now present under `CustomFields`.
3. For the rest: `GET` each supplier's form, merge
   `CustomFields[<that GUID>] = value` (preserving any other keys),
   `PUT` the full form back. Skip suppliers the source data has no value
   for (e.g. an overseas supplier with no ABN) rather than guessing.
4. Snapshot first (this bulk-modifies existing Supplier records), then
   spot-check afterward that both the new field and unrelated fields
   (`Name`, etc.) are unchanged.

## FBT (Fringe Benefits Tax)

**FBT runs on its own tax year: 1 April – 31 March** — completely out of
phase with a Jul–Jun income tax year. This means an `FBT Instalments`
asset account (prepaid instalments) can carry a real, correct non-zero
balance at income-tax year-end that has nothing to do with a BAS true-up —
zeroing it as part of a BAS/GST/PAYGW year-end close (above) would misstate
a real ATO position. Where available, cross-check any proposed BAS
year-end journal against the business's own ATO Activity Statement export
(the ATO Online Services "Accounts" transaction listing) before building
one by pattern-matching alone — it gives the authoritative lodged-amount
breakdown by tax type (GST/PAYGW/FBT instalment) to check GL-computed
figures against, and will surface prior-year uncorrected residuals (e.g.
an earlier FBT/PAYGW miscoding) hiding inside what looks like "this
year's" balance.

## PAYGW (PAYG Withholding) and Superannuation

MYOB typically keeps PAYG Withholding and Superannuation as Balance Sheet
liability detail accounts. Manager's own "Payroll liabilities" control
account is for its in-app payslip feature — if payroll/STP runs outside
Manager (the usual case, see below), leave that control unused and keep
MYOB's own detail accounts instead of mapping onto it.

**Payday Super, from 1 July 2026:** superannuation must be paid at the
same time as wages, not quarterly. If a go-live date lands on or after
this change, whatever STP tool is chosen alongside Manager must support
Payday Super.

## STP: Manager has no lodgement

Manager can calculate and record pay runs in the ledger but **cannot lodge
Single Touch Payroll** with the ATO — plan as though STP will never ship
in Manager
([forum thread](https://forum.manager.io/t/single-touch-payroll-australia/14617)).
STP is mandatory for Australian employers, including a single
employee-director.

### Options

**A. STP product beside Manager (typical).** Run pay + STP in a low-cost
STP app; post the payroll journal into Manager. Examples on the ATO
no/low-cost register: e-PayDay FREEPAY (free, single employee), Payroller,
Single Touch, AccXite —
<https://softwaredevelopers.ato.gov.au/no-cost-and-low-cost-solutions-single-touch-payroll>.
Before relying on any option, confirm: STP Phase 2 lodgement on the
intended tier; Payday Super support; an export/integration path into
Manager (report/CSV/API); one parallel pay run vs. the source system,
reconciled gross/PAYGW/super to the cent.

**B. Keep the old system for payroll only.** Lowest risk, but it isn't
fully retired.

**C. Registered BAS/tax agent runs payroll.** Higher cost; removes
compliance burden from the business owner.

**D. Directors' fees or dividends instead of wages.** Tax structuring
(PAYGW, Superannuation Guarantee, Div 7A) — an accountant's decision, not
a migration shortcut.

### Migration impact

- **History is unaffected** — past pay runs migrate as ordinary journals.
- **Only the forward process changes**, from the first pay run after
  cutover.
- **Do not cut payroll over mid-year** — YTD/payment-summary figures
  should start clean at the start of a financial year.
- Export payroll registers, leave balances, payment summaries, and STP
  finalisations from the old system **before** cancelling it.
- **Until a parallel pay run reconciles, do not cancel the old system** —
  regardless of ledger migration quality.

## Country localization (Manager mechanism, illustrated with Australia)

If an expected field like ABN doesn't even show up as an *input* on
Settings → Business Details, the cause usually isn't a bug — it's that the
business has no **Country** localization applied. Country selection
unlocks a whole extra section of country-specific fields, tax codes,
custom fields, report transformations, and extensions for that
jurisdiction (ABN lives inside the "Australia" section specifically, not
as a standalone universal field). **Where you set it is version-dependent**:
older Manager docs describe a Country dropdown directly on the Business
Details form, but on some builds there's no such dropdown there at all —
it's applied via **Settings → Extensions** instead. Check both places; if
more than one business exists in the same Manager account, comparing their
Business Details forms directly is the clearest confirmation of the gap.

**Confirmed the hard way, twice, on the same business: Country
localization's own Business Details fields (e.g. ABN) do NOT flow into
`business.fields` on `/api4/view-v1` at all** — not before applying the
Country extension, and not after. Treat this as a structural fact, not a
one-off glitch. `GET /api4/extension-batch?business=<name>` lists every
registered Extension (useful for discovering a country pack's bundled
report/tool extension, e.g. a Business Activity Statement or Taxable
Payments Annual Report extension) but does **not** help with ABN
specifically — the tax-code checklist, supplier-ABN screen, and Business
Details ABN section are built natively into Manager's UI rather than
delivered through the generic Extension/iframe system, with no known API
surface. Separately, `/business-form` (singular, no key) returns a genuine
401 for X-API-KEY auth — Business Details is owner/session-scoped,
deliberately walled off from Access Tokens, so none of this Country
localization data can be inspected or fixed via the API at all; it's
UI-only.

**The confirmed-working, version-independent alternative for any
business-level field a theme needs (not just ABN): Business-scoped Custom
Fields**, which — unlike Country-localization fields — do flow into
`business.fields`. See
[custom-themes.md § Business-level fields](custom-themes.md#business-level-fields-eg-a-business-tax-registration-number-not-appearing-in-businessfields--check-country-localization-first)
for the two-step setup this needs (a value entered against the business
record, and "Show custom field on printed documents" ticked) and why
skipping either step silently leaves `business.fields` empty.

## Record retention

**The ATO requires five years.** Keep a full report archive from the
source system regardless of what ends up in Manager — Manager holds the
data, but lodged BAS/tax-return/financial-statement PDFs prove what was
actually lodged, and MYOB access ends with the subscription. Keep PDFs of
every lodged BAS, tax return, and financial statement outside the
migration toolkit.

## Cross-checking during side-by-side operation

**Each BAS quarter is the real test during a side-by-side (dual-entry)
period:** produce GST figures in Manager and confirm they equal the old
system's GST return before lodging. Tax-code mapping is one of the
highest-risk items in a migration — balances can reconcile perfectly on
the Trial Balance while the BAS is quietly wrong, because a mis-mapped tax
code moves tax between BAS fields without changing the ledger at all.
Minimum before trusting Manager for compliance: one full BAS quarter
reconciled. Recommended: through a full annual return.

## MYOB export report names (AU/NZ editions)

MYOB Business Lite's own report names that are specifically AU-compliance
flavored (export as verification, not as build inputs — see
`myob-to-manager-migration`'s [runbook.md](../../myob-to-manager-migration/reference/runbook.md)):

| MYOB report | Use |
|---|---|
| **GST report** | Verification against Manager's Tax Summary, per BAS quarter |
| **GST return** | Verification against Manager's Tax Summary, per BAS quarter |
| **Superannuation payments** | Payroll-adjacent verification, if payroll is in scope |
| **Taxable payments annual report** | Only if the business pays contractors and lodges a TPAR |
