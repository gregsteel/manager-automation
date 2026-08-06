# Computing a Trial Balance from live API data

**The Trial Balance report's own UI is asking for a From–To range, but the
export doesn't mean what that implies.** The exported PDF still prints
**"As at {To}"** plus a basis (Accrual/Cash) — a cumulative balance sheet
position, not a period bounded by the From date the way a P&L date range
would be. Don't read a From date on this report as narrowing what's
included; only the To date matters for a Balance Sheet-style figure.

Manager's REST API may have **no working report/summary endpoint** on a
given install: both the `*-view` report endpoints (e.g.
`general-ledger-view`) and the full OpenAPI discovery endpoint (`GET /`)
can return **401 Unauthorized** with an Access Token even when ordinary
CRUD (form/list) endpoints work fine. Verify this on your own instance
before assuming either way. If report endpoints are unavailable, there is
no "give me the TB" call — reconstructing account balances from the
underlying documents instead is the fallback, useful for fast iteration
between manual PDF exports. It is **not** a replacement for an official
signoff export where one matters, because part of what it computes is
fundamentally incomplete — see below.

## What's exact

Journal Entry, Payment, and Receipt lines all carry explicit signed amounts
(`Debit`/`Credit` on a Journal line, a single `Amount` on Payment/Receipt
lines) — summing them per account is just arithmetic, nothing hidden:

- Journal line: `delta[Account] += Debit - Credit`
- Payment line: `delta[Account] += Amount`; the `PaidFrom` bank account gets
  `-= sum(line amounts)` (money left the bank)
- Receipt line: `delta[Account] -= Amount`; the `ReceivedIn` bank account gets
  `+= sum(line amounts)` (money arrived)
- Purchase/Sales Invoice **totals** (`invoiceAmount`) are also exact and map
  straight onto builtin AP (`-= invoiceAmount`) / AR (`+= invoiceAmount`) —
  the tax-inclusive total owed is never in question, only its internal split.
- A Purchase/Sales Invoice **line with no `TaxCode`** posts its full
  `Qty * PurchaseUnitPrice`/`SalesUnitPrice` to its `Account` with no hidden
  split (Purchase debits it, Sale credits it) — safe to include exactly like
  a Journal line.

## What's NOT exact — and why it's excluded rather than guessed

An ordinary Purchase/Sales Invoice line with **`AmountsIncludeTax: true` +
`TaxCode` set** posts a tax-inclusive unit price (e.g. `PurchaseUnitPrice:
79.99, TaxCode: "GST 10%"`). Manager splits this internally into a net
posting to the named expense/income account plus a GST posting elsewhere —
**the computed split is not echoed back anywhere in the API.** Re-deriving
a flat GST/VAT rate's split independently risks silently accumulating
rounding error across thousands of invoices, the same failure shape as the
`AmountsIncludeTax` silent-no-op risk (see
[invoice-linking.md](invoice-linking.md) and this skill's own Hard-won
facts). So two kinds of account are marked `exposed`/`incomplete` and
excluded from the comparison entirely, rather than silently reported
wrong:

1. Any account that is ever the target of a `TaxCode`-bearing invoice
   line's own `Account` field.
2. **Every tax code's own configured target `Account`** — this is a
   distinct exposure surface from (1) and easy to miss: the *implicit* tax
   amount a `TaxCode`-bearing line generates posts to the tax code's own
   account, never to the invoice line's own `Account`. A Lines-only scan
   for (1) is structurally blind to it. Discovered this the hard way: after
   correcting a tax code's rate from an erroneous 0% to its intended value,
   its target account kept reporting a stale, now-understated
   live-computed balance, because nothing in a Lines-only scan could ever
   flag it — the fix was to separately fetch every tax code's own `Account`
   field (`GET /tax-code-form/<key>`) for any code with transactions, and
   exclude those accounts unconditionally.

Gate (1) on the presence of `TaxCode` on the specific line, not on "any
invoice line ever touched this account" — an account can be the target of
both plain (no-`TaxCode`, exact) and tax-coded (inexact) lines at different
times, and the broader test wrongly flags accounts that are actually safe
most of the time. Test any such heuristic against a known-good baseline
before trusting its output — and re-test after any change to tax code
configuration, since exposure (2) can appear or disappear as tax codes are
added, repointed, or consolidated.

In a typical business, only GST paid/collected and a handful of ordinary
expense accounts fed by day-to-day supplier/customer invoices are
structurally exposed this way. Accounts that are only ever touched by
Journal Entries (BAS/tax clearing accounts, depreciation, director-loan
accounts, superannuation, hire-purchase accounts, AR, AP) are typically
safe from *this specific* failure mode — but verify this empirically
per-run for your own chart of accounts, not by assuming a category of
account is always safe.

## A separate blind spot: builtin AR/AP postings with no Customer/Supplier tag

**A builtin AR or AP control-account posting with no Customer/Supplier
link is real, correctly-posted ledger data — but the official Trial
Balance report (and anything else that reads "the account's labeled row")
silently excludes it, bucketing it into an unlabeled "Suspense" total at
the bottom of the report instead.** This is not a bug specific to one
account — it's the report's general handling of any builtin-control line
lacking `AccountsReceivableCustomer` / `AccountsPayableSupplier` (a lump
opening balance, an old "balance up" adjustment journal with no single
supplier to attribute it to, etc.). The underlying data is correct and
the raw ledger balance (Journal/Payment/Receipt/Purchase-Invoice lines
summed directly, bypassing the report) is unaffected — only the
report's own per-code line is short by exactly the unlinked amount.

**Detecting it**: sum every builtin-AR/AP line with no customer/supplier
tag, dated up to your comparison date — if that total matches "Suspense"
on the report to the cent, that's the mechanism, not a real gap. Confirmed
2026-08-06: a $87.62 unlinked builtin-AP journal line, from an 11-year-old
"balance up" adjustment with no single supplier in the *source* system
either, was flagged for years as a Balance Sheet reconciliation gap before
being traced to this — proven by comparing a raw ledger reconstruction
(all lines, ignoring linkage) against the source system's real figure: an
exact match, while the report's own labeled line was short by precisely
the unlinked amount. **Not fixable by "finding the missing transaction"**
if the source system itself never had a supplier for that line to begin
with (check the *original* source document, not just this system's own
data, before assuming a supplier tag is knowable) — leave it unlinked
rather than guess, and don't be misled into thinking the underlying data
needs reconstructing when it's already there.

**A stale exported PDF can look like a second, unrelated discrepancy on
top of this one** — re-export before concluding the gap is bigger than
the Suspense mechanism explains. Confirmed the same day: a Trial Balance
PDF exported two days earlier showed the account's labeled line $40 higher
than a fresh re-export of the identical date/range, after an unrelated
correction elsewhere in the ledger changed that account's linked total.
Always regenerate the report immediately before trusting it for a
gap-sized-this-precisely comparison, rather than reusing an old export.

## A separate blind spot: Retained Earnings (and other equity/rollup accounts)

**An equity "rollup" account like Retained Earnings can be unreliable even
with no `TaxCode` exposure at all.** For a cumulative-since-inception
export, a Trial Balance report may not simply print such an account's raw
ledger balance — it can instead compute a displayed figure that folds in
cumulative net profit which was never actually posted to that account via
any journal. Test for this directly: sum the raw ledger postings to the
account yourself, and compare against the report's own displayed
"Net profit (loss)" subtotal and the account's displayed balance. If
`net profit − raw ledger sum for the account == the report's displayed
balance for that account` to the cent, the report is doing exactly this —
computing the figure, not just printing the ledger.

This is a distinct question from whether the underlying *ledger* runs an
automatic year-end close — that's about what's actually posted to the GL;
this is about what the *report* additionally computes on top for display,
independent of any manual closing journals. Don't assume manually-applied
closing journals were necessary, or unnecessary, without checking this
relationship numerically first — treat any other equity/rollup-shaped
account with the same suspicion until proven otherwise by a real
comparison, not by reasoning in advance about what "should" be safe.
Where this class of account is found, hardcode it into a known-unreliable
set rather than try to infer it structurally — there's no field-level
signal (like `TaxCode`) that flags it automatically.

**Manager does not run a year-end close automatically** (confirm this on
your own instance rather than assume it either way): a business's own
"End of Year Adjustment"-style journals (rolling current-year earnings into
retained earnings, one per fiscal year) may need to be entered/migrated
explicitly like any other journal, or the whole equity section stays wrong
indefinitely.

### The fix: real year-by-year P&L closing journals, not another equity shuffle

A plain equity-only correcting journal (`Dr`/`Cr` directly between the
rollup account and something else) **cannot** fix this class of gap, no
matter how carefully its amount is computed — the report re-sums all-time
P&L from the underlying Income/Expense accounts on every render, so any
equity-only entry is invisible to that computation; this is provable by
the fact that pre-existing equity-only "close the year" shuffles (however
many years' worth already exist) are already fully priced into the wrong
number you're seeing. The only fix that actually changes the report's
output is a real closing entry that **zeroes the P&L accounts themselves**
— one journal per fiscal year, each line crediting/debiting an Income or
Expense account by exactly that year's own net movement (so the account
starts the next year at zero), balanced by a single line moving the same
total into a current-year-earnings holding account. Do this for **every**
fiscal year since inception, not just the years since the gap was
noticed — if the ledger has never been closed at the P&L-account level,
none of the history has been zeroed, and the report keeps re-summing all
of it regardless of how old.

**Route each year's real closing entry through the same current-year-earnings
account any pre-existing equity shuffle already uses**, so the two net
against each other: the pre-existing shuffle already moved that year's
*assumed* profit/loss figure out of the holding account into the rollup
account, so crediting/debiting the holding account with the *real,
today-computed* figure leaves only the difference between old-assumed and
real-computed sitting there — which is the actual signal to inspect, not
noise to route around. A large residual here means real data has changed
since the old figure was computed (an invoice fix, a recovered journal) or
the old figure was always slightly off; a small one (single/low-double
digits per year) is ordinary. **Investigate every non-trivial residual
before applying that year** — trace it to specific transactions rather
than accepting a plausible-sounding number, the same discipline as any
other reconciliation gap. Apply one fiscal year at a time (not the whole
history in one batch) so a mistake in one year's computation doesn't
compound silently across the next ten — snapshot first, since this touches
every P&L account across the ledger's entire history.

Only close a fiscal year this way once it has itself been formally closed
wherever else the business's books are kept authoritative (its own
year-end journal exists) — don't get ahead of a still-open year. If the
current year is still open there, leave it open in Manager too; closing it
prematurely just means redoing it once that close (and possibly a same-day
correcting entry against a BAS-style clearing account, if one applies —
see [tax-au.md](tax-au.md) for the Australian version of that pattern)
actually lands.
