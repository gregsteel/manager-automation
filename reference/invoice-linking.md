# Invoice-linking mechanics (Accounts Payable and Accounts Receivable)

How Manager applies Payments/Receipts/Journal Entries to Purchase/Sales
Invoices, how to find the correct target on each side, and the failure
modes that make this one of the highest-risk operations in a migration —
a wrong or careless fix here can silently misstate real money across many
invoices at once. Read this before writing any script that creates or
audits a `PurchaseInvoice`/`AccountsPayableSupplier` or
`SalesInvoice`/`AccountsReceivableCustomer` link.

The two sides need different techniques and carry different risk profiles.
AP has a reliable join (via each bill's own payment-reference data) and a
real automatic-cascade danger (below). AR usually has no equivalent join,
but a better one is often available (the source system's own invoice
status/paid-amount), and builtin AR frequently does **not**
auto-cascade the way builtin AP does — see
[Accounts Receivable](#accounts-receivable--mirror-problem-different-risk-profile)
below. Verify both behaviors on your own instance before trusting either.

## The bill-payment-reference join (the core AP technique)

Each bill's own harvested detail usually includes a `payments[]` array with
a `reference_no` field — a reliable join key from a MYOB payment reference
(e.g. `"SP000086"`) straight to its exact bill number and supplier,
**without needing the bank harvest at all**. This is especially valuable
for director-funded bills (`Dr AP / Cr Advances from Company Director`, no
bank line), since a bank-harvest join has nothing to match against for
them. Where the same reference number is reused across multiple bills,
fall back to exact amount + date disambiguation. The same join also
resolves bank-funded AP Payments that have no bank-harvest match either
(e.g. pre-feed manual references) — for those, leaving them to resolve via
FIFO application is usually harmless (see below for when it isn't).

This join is the backbone of AP-linking, AP-audit, and bill-matching
scripts alike.

## Field mechanics

- **Builtin AP/AR GUIDs, not chart accounts, clear invoices.** Purchase
  Invoices: builtin AP + `AccountsPayableSupplier` (+ optional
  `PurchaseInvoice`). Sales Invoices: builtin AR + equivalent AR fields.
  Posting to a plain chart account instead leaves the real invoice open and
  drives the chart account itself negative — see
  [chart-of-accounts-and-banking.md § Builtin AR/AP/Retained-earnings controls](chart-of-accounts-and-banking.md#builtin-arapretained-earnings-controls)
  for the general fact, or `myob-to-manager-migration`'s
  [manager-import.md §Builtin AP vs chart 2-1800](../../myob-to-manager-migration/reference/manager-import.md#builtin-ap-vs-chart-2-1800-accounts-payable)
  for the MYOB-specific version.
- **`PurchaseInvoice`/`SalesInvoice` line fields take the Manager `Key`
  (GUID), not the human-readable `Reference` string.** Passing a Reference
  string produces a 500 error trying to cast it to a GUID. Build any lookup
  keyed to the invoice's `key` field, not its Reference.
- **Journal Entry lines use explicit `Debit`/`Credit` fields, not the
  signed `Amount` field Payment/Receipt lines use.** A Journal line with
  `Account=builtin AP`, `AccountsPayableSupplier`, `PurchaseInvoice`, and a
  `Debit` amount reduces Balance due exactly like an equivalent Payment
  does — verify this on your own instance before assuming only Payments
  count (see the caution section below).
- **List endpoints may not expose `Reference`,** even when the
  corresponding form endpoint does. An idempotency check built by
  collecting `Reference` values from a list endpoint can silently return an
  empty set forever — it won't error, it just never matches, so re-running
  a builder duplicates every record. Verify list-endpoint fields against
  the form endpoint before relying on one for a dedup key; if a field is
  missing from the list, fetch each existing record's full form instead.
  Budget for that per-record cost in any idempotent Payment/Receipt
  builder.
- **Credit-note-shaped bills (negative `invoiceAmount`) close in the
  *opposite* Debit/Credit direction from a normal bill.** For an ordinary
  bill, closing it is `Debit builtin AP (+PurchaseInvoice) / Credit
  <funding account>` — a Debit brings a positive `balanceDue` down to zero.
  For a credit note, `balanceDue` is already negative, so bringing it *up*
  to zero needs the mirror image: `Credit builtin AP (+PurchaseInvoice) /
  Debit <funding account>`. Don't apply the normal-bill template blindly to
  a negative-amount invoice — check the sign first. A remaining small
  negative balance after this can be a genuine supplier refund routed
  through an unusual account rather than a bug; confirm against the source
  system before assuming it's an error.

## FIFO-cascade risk — the central AP danger

**Manager's builtin-AP payment application can auto-apply to the oldest
open invoice for a supplier when a Payment has no explicit
`PurchaseInvoice` link.** For a supplier with enough invoices, this means a
generic, unlinked Payment can silently close the wrong invoice — the
invoice it was actually meant for may show `PaidInFull` too, purely by
coincidence of matching amounts, while a completely unrelated invoice
absorbed the real payment and every invoice after it in the sequence
shifts by one.

This is **not** dangerous when the skipped invoices are genuinely fungible
(recurring bills of the same amount from the same supplier — which
specific month's bill a generic payment lands on doesn't matter if the
amounts are identical). It **is** dangerous specifically when a
differently-funded invoice (director advance, a different loan account, a
partial or split payment) sits in the middle of an otherwise-uniform
sequence — that invoice can show `PaidInFull` from cascade alone while
never having received a payment of its own.

**Before creating any batch of Journals/Payments meant to close specific
invoices, re-fetch each target's live `balanceDue` immediately before
acting and require it to equal the amount about to be applied — never
trust an earlier investigation snapshot.** Live balances can have shifted
between when you looked and when you act, especially in a large batch.

**The fix for a cascade victim is just "create the correct explicit link
for the full amount" — there is no need to find and manually redirect
whatever generic payment is currently squatting on it.** Creating the
correct, explicitly-linked entry for an invoice's true full amount (from
its own reference/reimbursement trail, not its current partial live
balance) reliably drops that invoice's balance to exactly zero; the
generic payment that was previously misapplied gets freed to cascade
wherever Manager's live recompute decides it belongs next (another open
invoice of the same amount, or nowhere, harmlessly). After any such batch,
re-check every invoice business-wide for new negative balances — don't
assume freeing up a stray payment is harmless without verifying it.
Practical implication: don't spend time tracing exactly which stray
payment caused a mismatch before fixing it — identify the target's true
correct amount, create the correct link, and verify no new overpayments
appeared anywhere afterward.

**A genuinely *missing* invoice (not just a wrongly-linked payment) can be
the root cause of a cascade victim elsewhere, and a supplier-level
Overpaid status is the tell.** Confirmed 2026-08-04 (`CIB Accountants &
Advisors`, see docs/MIGRATION_DIFFS.md): a 2015 bill was never
reconstructed as a Purchase Invoice at all (it only existed as a MYOB
`General journal; Purchase` entry — see manager-import.md's table), but
its *payment* had already been migrated, sitting unlinked
(`PurchaseInvoice: null`). With no invoice to attach to, that payment's
full amount cascaded onto two completely unrelated, much later invoices
(2019 and 2025) — both showed `PaidInFull`, but their own real payments
had never been migrated either. **The diagnostic**: sum every invoice's
`invoiceAmount` and every payment's `Amount` for the supplier separately —
if they don't match, the difference is real money with nowhere correct to
go, even though every individual invoice you check one at a time shows
`PaidInFull`/`balanceDue: 0`. The supplier list's own `status: "Overpaid"`
flag is exactly this same signal, surfaced automatically — worth checking
proactively on any supplier touched by a P&L/AP reconciliation gap, not
just when a script already flagged it. **The fix has as many parts as
there are broken links**: reconstruct the missing invoice, explicitly link
the freed-up stray payment to it (don't rely on cascade even if it happens
to land right), and separately create whatever payments the *other* now-
exposed invoices are missing — verify each target's live `balanceDue`
immediately before creating its journal, same discipline as
`build_director_clearing_journals.py` (a director-funded bill's own
payment shape, `Dr builtin-AP (linked PI+supplier) / Cr Advances from
Company Director`, no bank line — check the MYOB journal export's own
Code column for the payment before assuming it's bank-sourced).

**MYOB reference numbers repeat across different years/eras** — a bare
number like `00000776` can belong to two completely unrelated documents
(e.g. one from 2015, another from 2025). Any "does this already exist in
Manager" check must match the *full* reconstructed reference (this
project's convention: `<myob-ref>-<YYYYMMDD>`), never a bare-number
prefix match — a prefix match will false-positive on an unrelated
document from a different era and silently skip a genuine gap.

`scripts/fix_general_journal_gaps.py <code> [--apply]` automates the
whole missing-"General journal; Purchase"-entry pattern end to end
(parse the MYOB journal export → check GST ratio → find the matching
orphan payment via the ledger cache → create + link), validated across
60+ entries on `6-4600` (see docs/MIGRATION_DIFFS.md). Two real bugs
surfaced building it, both from comparing a MYOB string code (e.g.
`"2-2400"`) against a Manager account UUID key — they will never be
equal, so any filter/lookup built that way silently returns nothing
(no exception, just an empty or all-zero result) rather than erroring.
Keep MYOB-side string-code operations and Manager-side UUID-key lookups
in clearly separate variables, never reuse one name for both.

**Cache the full Payment/Journal/Receipt ledger locally before doing more
than one or two supplier-level AP audits.** Each `audit_supplier_ap.py`
run rescans all ~3900+ Payments/Journals/Receipts from scratch
(`get_form` per record) to find one supplier's lines — fine once, but
repeatedly timing out (>120s) across several suppliers in one session.
`scripts/cache_ap_ledger.py` dumps every record's full form content to
`out/manager/ap_ledger_cache.json` once (~2 minutes); after that,
building a `{reference: record}` or `{supplier_key: [records]}` index
from the cache and looking up by key/reference directly is instant. Only
the actual write (`PUT`/`POST`) still needs a live API call — reads don't.
Re-run the cache builder after any batch of writes that might be looked
up again in the same session (it's a snapshot, not live).

**A supplier-level AP audit (`scripts/audit_supplier_ap.py`) must scan
Receipts too, not just Payments and Journals.** Confirmed 2026-08-04
(NRMA Insurance): a supplier with credit notes (MYOB `SN`-prefixed bills,
negative `invoiceAmount`) can have those notes cleared via a **Receipt**
(money coming back from the supplier) rather than a Payment — a
Payment/Journal-only scan will under-count "total cleared" and produce a
diff that doesn't match the supplier's live `accountsPayable` figure at
all, even though the underlying math is sound. If a supplier's computed
diff doesn't match its live AP balance, check for uncounted Receipt lines
before assuming the script (or your understanding of the supplier) is
wrong.

**Don't assume a historical "General journal; Purchase/Sale" entry's tax
is a clean 10%-inclusive split — check the ratio first.** CIB
Accountants' missing 2015 entry was exactly 10% ($370 GST on $3,700),
safe to reconstruct with `AmountsIncludeTax:true` + the `TaxCode` field
and let Manager compute the split. Four missing NRMA Insurance entries
from the same era were **not** clean 10% (e.g. $115.66 GST on $1,220.19 —
about 9.48%, not 10%) — using the TaxCode approach there would silently
produce a different, wrong GST figure than what MYOB actually recorded.
When the ratio doesn't check out, reconstruct with **two explicit
no-`TaxCode` lines** instead (the expense account for the exact ex-tax
amount, `2-2400`/`2-2200` for the exact GST amount, both read directly off
the original MYOB journal's own line breakdown) — this reproduces the
historical figures exactly regardless of what rate was actually applied
at the time, and doesn't touch the tax-code computation at all.

## Missed vs. wrong links — audit for both

**A missed invoice link is trivial to detect; an incorrect one is not —
audit for both, not just the first.** Looking only for absence of a link
(`PurchaseInvoice` field empty) is a one-line query, but it is structurally
blind to a payment that *has* an explicit `PurchaseInvoice` set but points
at the *wrong* invoice: it reads identically to a correct link in any
"already linked, skip" scan.

**Run a standing audit** (read-only): independently re-derive the expected
target for every explicitly-linked Payment/Receipt/Journal via the same
join used to create the links, and flag any mismatch against what the
line's `PurchaseInvoice`/`SalesInvoice` field actually points to. A flagged
case does not always mean a wrong financial link — it can be something as
mundane as a mangled contact name from an import bug, where the underlying
invoice number matches correctly but a text field was garbled. Distinguish
the two before acting: a name fix is safe and single-field; an actual
wrong-invoice link needs the same careful re-derivation as any other
Balance-due fix. Re-run this audit after any batch of linking fixes — it's
cheap, and it's the only mechanism that catches a *wrong* link as opposed
to a *missing* one.

## Why extreme caution is warranted around Balance-due fixes

A plausible-looking fix for AP Balance-due errors can compound across
several sequential attempts — each one individually reasonable — into a
large, hard-to-detect erroneous overpayment across many invoices. This
happens through a predictable set of mistakes, each worth guarding against
explicitly:

- **Verifying a "duplicate" hypothesis against a stale or different
  artifact** (a pre-import export, a docstring, a single manually-checked
  example) **instead of the live object being acted on.** A Journal that
  looks like a duplicate of a bill's own lines, based on a pre-import
  export, may in the live system actually be a distinct, legitimate record
  (e.g. "this bill was funded by the director," not "this bill's normal
  expense recognition"). Deleting it destroys real liability history and,
  if replaced with a fabricated bank payment, creates cash that never
  moved. **Before deleting any ledger object, fetch and log its full live
  field content — the hypothesis must be checked against the actual object
  being deleted, not a plausible-looking artifact from elsewhere.**
- **Trusting a documented behavioral claim about which entity types affect
  Balance due** (e.g. "only Payments, not Journals, decrement it") without
  re-verifying against the live instance. If a Journal Entry line with the
  right builtin-account/supplier/invoice fields set *does* reduce Balance
  due the same way a Payment does, and a fix assumes otherwise, recreating
  records "to be safe" can double up on invoices that were already closed
  correctly — pushing Balance due negative across the board.
- **Assuming a "move to a different account" operation was a true
  in-place update** rather than a copy that leaves the original behind.
  If it created new records instead, the old ones remain live and get
  counted a second time by any later fix that doesn't specifically check
  for orphans on the original account.

**Any fix in this territory must, per invoice affected:** (1) enumerate
literally every live entry that could be reducing its Balance due
(Payments and Journals both, matched on the invoice's own key, not
assumed by type); (2) check for orphaned records left behind by any
earlier "move to a different account" operation, verified by confirming
the old reference no longer exists rather than only checking the new one
does; (3) reconcile down to exactly the entries that should exist; (4)
verify via the live aged-payables/balance-due view and per-invoice balance
directly — not just an overall Trial Balance reconcile, which can look
correct even when individual invoices are badly wrong in offsetting
directions. Take a full backup/snapshot before any batch of writes in this
category, and do not skip step (4) even when steps (1)–(3) seem obviously
correct.

## Accounts Receivable — mirror problem, different risk profile

Sales Invoices with no Receipt/Journal link show as permanently overdue in
Manager even when the underlying invoice was genuinely paid — the same
surface symptom as the AP linking gap (Receipts hit builtin AR with no
`AccountsReceivableCustomer`/`SalesInvoice` link). But the cause, the fix,
and the risk are all different in kind on this side — do not port the AP
playbook mechanically.

### Ground truth is better than a join: use the source system's own invoice status

There is often no AP-style payment-reference join available on the AR
side. But the source system's own harvested invoice record may not need
one — many exports carry the invoice's own `status` (e.g. `"Closed"`) and
paid-amount directly. Check this business-wide before writing any matching
code: if the source system's own records show most or all invoices fully
paid, that confirms the Manager-side gap is purely a migration linking
problem, not a real outstanding AR balance, before spending any effort
building a matching algorithm.

### The `SalesInvoice`-style link field may be entirely read-only via the REST API

**Confirmed on one instance, worth checking early on any other:** setting
an explicit invoice link on a Receipt or Journal Entry line
(`line["SalesInvoice"] = <key>`, mirroring the AP side's working
`PurchaseInvoice`) can silently fail to persist — not just on `PUT`
(update), but on `POST` (create) too. Tried multiple plausible field
names/shapes (`SalesInvoice`, `Invoice`, `SalesInvoiceKey`,
`SalesInvoiceReference`, `AccountsReceivableInvoice`, a nested `Invoices[]`
allocation array) against a live instance — every one returns a
success/no-error response, but the field is simply absent on the next
`GET`. The identical GET-merge-PUT mechanism works perfectly for AP's
`PurchaseInvoice` on the same API. **Do not assume the AR side is
API-writable just because the AP side is** — verify with one real
GET-after-PUT round-trip before building a linking script around it. If it
turns out not to be writable, the "edit the existing Receipt to add the
link" plan below is not viable via API at all — you're left with either
the Manager UI directly (the "Invoice: Automatic ▾" dropdown on a
Receipt's own line) or, if the real problem is money never having been
migrated at all (see the cascade section below), reconstruction — which
turns out to be the more common actual fix.

### The cash already arrived — edit in place *when the Receipt exists*; reconstruct when it doesn't

**This is the central difference from AP, but check which case you're in
before choosing a fix.** On the AP side, some bills may genuinely have no
Payment/Journal at all (e.g. funded by a director advance with no bank
line), so creating a new Journal is correct there. On the AR side the
same "genuinely missing" case can *also* happen — most often as one leg of
a **split payment**: MYOB shows an invoice paid via two or more separate
transactions, and only some of them were migrated as Manager Receipts. In
that case the money for the missing leg truly never arrived in Manager,
and creating a new Receipt (dated and amounted exactly per the source
system's own payment record) is correct, not a double-count — there is
nothing existing to edit. Only when a Receipt/Journal already carries the
full, correct amount and is merely missing the link field does "edit in
place, never create a new record" apply. Determine which situation you're
in by checking the source system's own **per-payment** records (see
below), not just whether the invoice's aggregate total looks explainable.

### Builtin AR cascade can get the aggregate right while attaching the wrong specific Receipt — "balance is zero" is not proof of a correct link

**This supersedes an earlier, wrong version of this note that said some
instances show no cascade evidence at all.** Cascade evidence isn't always
as obvious as an invoice going `Paid`/`Overpaid` — confirmed directly that
builtin-AR cascade can apply a Receipt's amount **oldest-invoice-first,
splitting it across invoice boundaries** when a receipt's amount overshoots
one invoice's remaining balance, the same reasonable behavior you'd want
from a real payment-application engine. This is *not* the same as
"broken" — the danger is specifically what it does when the underlying
Receipt data is incomplete: if some of a customer's real payments were
never migrated (see above), cascade quietly "solves" the earlier invoices
in the queue using money that actually belonged to *later* ones, and the
resulting shortfall lands entirely on the last invoice(s) — every invoice
in between can show a perfectly clean `PaidInFull` the whole time. **A
business-wide "any negative balances or overpayments?" check, which is
what earlier guidance here recommended as sufficient, will not catch
this** — it only catches cascade going wrong in the "too much money"
direction, not "right total, wrong specific attribution."

Confirmed with a concrete example: a Sales Invoice's own transaction view
in Manager showed it "paid" by two Receipts/amounts that, cross-checked
against the source system's real per-invoice payment history, belonged to
a *completely different* pair of transactions — different dates, different
amounts — coincidentally summing to the same total. The invoice showed
`PaidInFull` the entire time this was wrong.

### The real diagnostic: match every individual source-payment record, not the invoice aggregate

Given the above, checking "does Manager's Receipt/Journal total for this
customer equal their invoice total" is not a reliable audit — it can pass
even when specific invoices are wrongly resolved by cascade. The reliable
check operates at the level of **individual payment records**:

For every Sales Invoice, read the source system's own per-invoice payment
history (e.g. MYOB's harvested `payments[]` array — each entry has its own
`date`, `amount`, `reference_no`). For each individual payment record,
search that customer's Manager Receipts/Journals (scanning full forms, not
list endpoints — see "List endpoints may not expose `Reference`" above)
for an exact date+amount match. A payment record with no match at all is
**genuinely missing from Manager**, regardless of what the invoice's
current aggregate `balanceDue` shows. `scripts/audit_ar_receipts_vs_myob.py`
implements this end to end (read-only) and is the pattern to reuse: it
found 14 missing individual payment records across 5 customers on one
instance, every single one being one leg of a split payment invisible to
any aggregate-level check.

Reconstructing the missing payment records (as new Receipts, per the
section above) and then re-checking is often sufficient on its own —
cascade, once given the complete and correct pool of money, can resolve
everything correctly without ever needing an explicit link field (useful
precisely because that field may not be API-writable at all, per above).
Verify success business-wide the same way as the AP side: re-check every
invoice's status/`balanceDue` afterward — not just the ones you touched —
and confirm both zero new overpayments **and** that the ones you set out
to fix actually reached `$0.00`, not just "closer than before."

Two more things confirmed the hard way while doing this:

- **A "missing" payment record isn't always actually missing — check for it
  parked under a *different* reference/description first.** Grouping
  Manager's AR-crediting records by customer key (to compare against the
  source system's per-customer payment history) is structurally blind to a
  Receipt that credits builtin AR with the right date and amount but has
  **no customer tag at all** — it won't appear under any customer's bucket,
  so it looks identical to a genuinely absent record. Before creating a new
  Receipt for a payment record that seems to have no Manager match, search
  business-wide by exact date+amount alone (not scoped to a customer) —
  including records still parked in a "review"/suspense holding account
  from an earlier migration pass (e.g. `9-9999 Bank transactions suspense`
  with a `LineDescription` literally saying `REVIEW customer unresolved:
  <reference>` is a strong, unambiguous match, not a coincidence). If a
  real, untagged match exists, the fix is to `GET`-merge-`PUT` it to add
  the customer link (and correct its `Account` if it's parked somewhere
  other than builtin AR) — not to create a new Receipt alongside it, which
  silently doubles the cash.
- **Never create a transaction dated after today's real-world date, even
  when the source system's own ground-truth record says to** — see
  SKILL.md Golden rule 11. Stop and ask first instead.

### Older, narrower matching technique (still useful for a genuinely unlinked Receipt with no aggregate-level clue)

If the per-payment audit above finds a Receipt that legitimately has no
corresponding invoice reference anywhere obvious (rather than an invoice
just being short a specific missing payment), these description-based
hints can narrow it down, in priority order:

1. **Invoice number embedded in the description.** Bank-feed descriptions
   often already contain it verbatim (e.g. a payment description quoting
   the invoice number directly, or a generic "Payment for <number>" note).
   Extract any numeric token that looks like an invoice reference, try it
   bare/zero-padded/stripped against every customer's invoice `Reference`,
   and require an exact amount match too before accepting it.
2. **Customer name in the description**, with no invoice number — match to
   that customer's earliest unclaimed invoice of the exact amount (FIFO by
   issue date).
3. **No hint at all** (blank or generic description) — search every
   customer's unclaimed invoices for an exact amount match issued within a
   reasonable date window of the receipt date (a window a little wider
   than typical payment terms), and only accept a match if **exactly one**
   customer's invoices could explain it. Reject as ambiguous rather than
   guess when more than one customer's invoices could equally explain the
   same amount.

### A receipt total higher than invoice total means invoices are missing; lower (per customer) can mean payments are missing

Before trusting any AR-linking result as complete, sum total Receipts
crediting builtin AR against total Sales Invoice amounts business-wide. If
Receipts meaningfully exceed invoices, some sales were never created as
Sales Invoice documents at all — a different, deeper problem than an
unlinked Receipt. A useful tell: any active customer with Receipts but no
Sales Invoices at all is a strong signal that customer's early sales were
recorded only as journal entries in the source system and never migrated
as proper invoice documents.

The mirror case matters too, **per customer** rather than only in
aggregate: if one customer's total Receipts fall short of their total
invoice amounts, and the source system's own records show every one of
that customer's invoices as fully paid, that shortfall is a strong signal
of exactly the missing-split-payment-leg problem above — cascade will mask
it as a clean-looking `PaidInFull` sequence with the whole deficit
compressed onto whichever invoice sits last in that customer's queue,
rather than spreading visibly across all of them.

Reconstruct missing invoices from the source journal export directly
rather than by hand: read every relevant line programmatically, don't
hand-transcribe amounts. Some source exports split what should be a single
debit into two adjacent rows (e.g. a tax-sized row and a total-sized row)
— summing only the first row badly undercounts any multi-line invoice; sum
every matching row per transaction. If GST/VAT is a flat rate in the
relevant jurisdiction, computing a tax-inclusive line amount from a
tax-exclusive one is simple multiplication, no proportional-split math
needed — but verify this against a known example before trusting it at
scale.

Before creating any reconstructed invoice, check for interaction risk with
any already-completed AR-linking batch: would a newly-reconstructed
invoice have been a better match for a receipt that an earlier, looser
pass already fuzzy-matched to something else? Check whether any
already-linked receipt in the affected date range points at a Sales
Invoice at all — if none do, creating the missing invoices can only help
previously-unmatchable receipts and cannot disturb a verified link.
Re-run the AR-linking pass afterward; it should pick up the new invoices
automatically.

### Known failure mode: duplicate-amount collisions

The technique above deliberately refuses to guess when amount+date alone
can't disambiguate. A customer that issues many invoices of the same round
amount will leave some genuinely ambiguous receipts unmatched — this is
expected, not a bug, and should be reported as a small residual rather
than forced closed. Resolving these needs the source system's own
line-item detail cross-referenced against the receipt's own bank-statement
description, not more amount-matching — treat it as a manual or
semi-manual pass, not a bigger algorithm.
