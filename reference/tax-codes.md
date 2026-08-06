# Tax codes: rate verification and one-account-per-code design

## A tax code's name is not proof of its rate — verify directly

A tax code can be named "GST 10%" (or equivalent) while its actual
configured **Tax rate is set to Zero (0%)** in Settings → Tax Codes — a
plain setup mistake, unrelated to how any invoice was created (API or UI
entry would both be equally affected). This is easy to miss because
**every symptom looks like a downstream data problem rather than a
configuration one**: invoice totals, Balance due, and AP/AR are all
correct regardless (they're driven by the tax-inclusive total, not the
rate), so nothing looks wrong until GST/BAS reporting is actually checked.
The tell: Manager's own **Tax Summary report** (Reports → Tax Summary, for
the full history) shows "Net Sales"/"Net Purchases" exactly equal to
"Total Sales"/"Total Purchases" for that code, with "Tax on Sales"/"Tax on
Purchases" both blank/zero — meaning Manager computed no tax at all on
transactions tagged with it, no matter how large the total volume is.

There is no way to inspect or fix a tax code's `Rates` field via the API —
`GET /tax-code-form/<key>` shows both a `Rate` field (matched the intended
value) and a separate `Rates` array (held the real, wrong value); a `PUT`
attempting to correct `Rates` directly was silently accepted and ignored.
This has to be fixed in Manager's UI: Settings → Tax Codes → the code →
Tax rate → set the correct percentage → Update.

**Confirm the fix took effect two ways** before trusting it:
1. Create one throwaway test invoice using the tax code and check whether
   the resulting document shows the tax component (e.g. a $110
   tax-inclusive line should show $10.00 tax, not $0). Delete the test
   invoice afterward.
2. Re-check the Tax Summary for a period containing a transaction created
   **before** the fix. If it now shows correct tax on that older
   transaction too, Manager recalculates tax live from the tax code's
   *current* configuration rather than locking it in at transaction-creation
   time — meaning the rate fix alone very likely already retroactively
   corrected the calculation for every historical transaction on that code,
   with no per-invoice data migration needed. Verify this per Manager
   version/install rather than assuming it.

## Manager only supports one target GL account per tax code — adopt that design, don't route around it

A source system may split a tax into two Balance Sheet accounts (e.g.
`GST collected` for sales, `GST paid` for purchases), requiring periodic
manual journal transfers to clear/reset them at BAS time. Manager doesn't
need this: its BAS/Tax Summary report is generated **directly from
line-item tax codes**, not from any GL account balance, so a single "Tax
payable" account that sales credit and purchases debit nets to the true
liability/refund position automatically, with no manual clearing journals
ever required. Splitting it into two accounts to visually mirror the
source system provides no reporting benefit in Manager and adds a real,
permanent risk instead: anyone (or any automated process) creating a
document has to remember which of two near-identical tax codes to pick,
forever, and picking wrong silently misattributes the tax to the wrong
account. **Recommendation: consolidate to one tax code and one account**
even if the source system used two — reassign any documents already on a
second code back to the single code (this only changes the `TaxCode`
field, never the unit price/tax-inclusive flag, so invoice totals and
balances due are unaffected; verify this explicitly by comparing
`invoiceAmount` before/after rather than assuming a metadata-only change is
inherently safe), then fold whichever account stops being used into the
surviving one with a single consolidation journal (find and reallocate
everything on the retiring account, then a consolidation journal for the
frozen historical balance). Update any reconciliation logic to treat two
retired source-system accounts as one combined figure to compare against
Manager's single surviving account (the same aggregation pattern as
rolling multiple bank accounts up under "Cash & cash equivalents").

A **two-code split is only worth keeping** if there's a specific, genuine
reporting need to preserve the source system's two-account view going
forward — in which case, create a **second tax code** pointed at the other
account, and set **"Custom sales invoice title"** on it to the same display
text as the original (e.g. both show "GST 10%" on a printed invoice) so end
users don't have to consciously choose between two codes for what looks
like one concept. This still carries the "wrong code for this document
type" risk permanently — it's a deliberate trade of ongoing risk for
preserved historical-style reporting, not a free option.

## Country-localization tax-code checklists

A country's localization extension (e.g. Manager's "Australia" extension)
can add its own tax-code checklist with standard codes for that
jurisdiction. Creating a checklist code can **retroactively auto-tag
existing untaxed invoice lines** the moment it's created, with no manual
edit needed, and may post to a new, separate builtin-style account rather
than an existing one — see
[tax-au.md](tax-au.md#the-australia-tax-code-checklist) for the concrete
Australian version of this (which codes, the exact API behavior, what's
safe to blanket-apply vs. not) and
[tax-au.md § Country localization](tax-au.md#country-localization-manager-mechanism-illustrated-with-australia)
for the general Country-localization mechanism (gated fields, where it's
applied, the Business-scoped-Custom-Fields alternative).
