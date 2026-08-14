---
name: manager-automation
description: >-
  Ongoing Manager.io bookkeeping automation: direct REST API mechanics
  (COA, tax codes, invoice linking, journals, bank/cash accounts, custom
  themes), safety practices for scripted writes, and computing reports
  from live data. No MYOB or migration content — for that, see the
  myob-to-manager-migration skill, which depends on this one. Use when
  working on Manager.io API calls, invoice/payment linking, chart of
  accounts, tax codes, bank accounts, custom themes, or any bulk/scripted
  Manager operation outside a migration.
---

# Manager.io automation

Durable, reusable knowledge about **Manager.io itself** — its REST API's
real behavior, quirks, and safe-operation practices — independent of any
particular source system being migrated from. If you're migrating *from*
MYOB, see the sibling `myob-to-manager-migration` skill, which depends on
this one for everything Manager-side.

This skill's knowledge applies to **any** Manager.io business: routine
bookkeeping automation, one-off bulk fixes, dashboards, or a migration's
Manager-side half. Fork/extend it the same way as any skill — if you learn
something new and durable about Manager, add it here, not into a
project's own instance-only docs.

## Complementary tool: `manager-mcp`

[`flumpiey/manager-mcp`](https://github.com/flumpiey/manager-mcp) is an
MCP server exposing Manager as scoped, natural-language tools
(`issue_sales_invoice`, `record_customer_payment`, `transfer_between_accounts`,
etc.) — read-only by default, opt-in write/delete scopes, and a hard
denylist on access tokens, chart-of-accounts forms, and tax/currency
minting. **Prefer it for routine, human-initiated, single-transaction
bookkeeping** (record a payment, issue an invoice) — its scoping and
precondition checks are a real safety upgrade over hand-rolled API calls
for that use case. It is not a substitute for anything in this skill that
touches what its denylist blocks (COA, tax codes) or for bulk/scripted
operations across many records — reach for direct API access (below) for
those. Note: it ships its own skill also named `manager-accounting` —
distinct from (and not a replacement for) the CLI-based
`mprokopov/manager-ai-skills` one referenced below; don't confuse the two
if both come up.

**Not installed by default — set up on demand, torn down after.** This
repo does not keep `manager-mcp` registered as a standing MCP server; it's
brought up only for the routine bookkeeping task that needs it.

- **Recognizing when it's needed**: a routine, human-initiated,
  single-transaction bookkeeping ask (record a payment, issue an invoice,
  transfer between accounts) outside an active migration or bulk-fix
  session — the case above already says to prefer it for.
- **If its tools aren't present in the current session**, don't silently
  fall back to hand-rolled API calls for that routine task. Tell the user
  it needs `manager-mcp` registered and ask whether to (1) set it up now
  (clone/install it, register it — e.g. `claude mcp add` or an
  `.mcp.json` entry — pointing at this repo's `.env`
  `MANAGER_API_URL`/`MANAGER_API_KEY`, scoped to the minimum read/write it
  needs), (2) do it themselves, or (3) skip it and use direct API access
  for this one case instead. Don't install or register it without that
  confirmation — it's a standing server process and config change, not a
  reversible-in-place edit.
- **When the task that needed it is done**, tear the registration back
  down (e.g. `claude mcp remove`, or drop the `.mcp.json` entry) rather
  than leaving it registered indefinitely — this repo's default is off
  unless a task is actively using it. Say so before removing it, in case
  the user wants it left up for further routine work in the same session.

## Dependency: Manager.io API CLI (do not duplicate)

For quick reads/spot-checks (not bulk writes), the `manager-accounting`
skill CLI is available:
[`mprokopov/manager-ai-skills`](https://github.com/mprokopov/manager-ai-skills).
Typical local path: `../manager-ai-skills/manager`.

Credentials: workspace **`.env`** (`MANAGER_API_URL`, `MANAGER_API_KEY`). Desktop
Manager uses a **random local port** each launch — find it with
`lsof -nP -iTCP -sTCP:LISTEN | rg -i ManagerSe` or View → Toggle Developer Tools →
Sources. Set `MANAGER_API_URL=http://127.0.0.1:<port>/api2`.

```bash
set -a && source .env && set +a
../manager-ai-skills/manager reports aged-receivables --table
```

For bulk/scripted writes, use `scripts/lib_manager_api.py` (this skill's
own client) directly — see `scripts/` below. Do not reimplement the CLI.
Generic AP-audit helpers also live here (not MYOB-specific, so not in the
migration skill even though [invoice-linking.md](reference/invoice-linking.md)
uses them as its reference implementations): `scripts/audit_supplier_ap.py`
(one supplier's full AP picture), `scripts/cache_ap_ledger.py` (local
Payment/Journal/Receipt cache the AP audits share), `scripts/find_orphaned_account_refs.py`
(ledger lines still pointing at a deleted-and-recreated account key),
`scripts/link_open_invoices.py` (matches raw bank-feed Payments/Receipts
with `Account=None` against open Purchase Invoices *and* Sales Invoices by
amount + date window — combinations of up to 3 records too, for a
foreign-currency charge that posts as two separate bank lines — links
explicitly — never FIFO cascade — and reports, but never auto-links,
amount-mismatched "close" candidates likely explained by FX settlement
drift; see [reference/reconciliation-matching.md](reference/reconciliation-matching.md)
for the matching technique this generalizes from. **The canonical generic
linking engine** — myob-to-manager-migration's `myob_delta/link_payments.py`
imports `find_suspense_records`/`generate_combos`/`greedy_assign`/`link_ap`/
`link_ar`/`resolve_party`/`verify_balance` from this module rather than
reimplementing them; only MYOB-specific candidate-sourcing lives there.
Superseded the former `categorize_bank_payments.py`, which duplicated
this engine's AP-only, single-record-match half), `scripts/attach_purchase_images.py`
(the one documented, deliberate exception to "always mutate via the API,
not SQLite" — Manager has no REST-API upload path for the receipt-viewer
image; writes `INSERT OR REPLACE INTO Images (Key, ContentType, Content,
Timestamp)` directly, `Key` = the parent invoice's own Key, `Timestamp` a
.NET `DateTime.Ticks` value — requires Manager Desktop fully quit and
refuses to run otherwise).

## Read first (progressive disclosure)

| Doc | When |
|---|---|
| [reference/invoice-linking.md](reference/invoice-linking.md) | How Manager applies Payments/Receipts/Journals to invoices, the AP cascade risk, why Balance-due fixes need extreme caution |
| [reference/chart-of-accounts-and-banking.md](reference/chart-of-accounts-and-banking.md) | COA creation (protobuf + REST API), builtin AR/AP/RE, Bank-and-Cash accounts, Start/Lock Date |
| [reference/tax-codes.md](reference/tax-codes.md) | Tax code rate verification, one-GL-account-per-code design, country-localization checklists |
| [reference/custom-themes.md](reference/custom-themes.md) | Custom HTML themes for documents/reports, the `/api4/view-v1` contract, business-level fields |
| [reference/live-trial-balance-computation.md](reference/live-trial-balance-computation.md) | Computing a TB from live API data, the tax-line exposure caveat, the Retained-Earnings blind spot + year-by-year real-close fix |
| [reference/payroll.md](reference/payroll.md) | Payroll/STP-style lodgement — Manager has no lodgement feature |
| [reference/manager-ui-search-links.md](reference/manager-ui-search-links.md) | Linking a generated dashboard row into Manager's own filtered UI list (no per-record "View" link exists/is safe; a list-search link is) |
| [reference/reconciliation-matching.md](reference/reconciliation-matching.md) | Matching two pools of dated dollar amounts with no shared key — shape detection by account codes + debit/credit direction, bounded group matching, corroboration-gated wide windows, causal-direction scoring, verifying a tool's own total against the real balance |
| [reference/tax-au.md](reference/tax-au.md) | Country-specific: Australian GST/ABN/BAS/PAYGW/FBT/Super/STP facts |

## Golden rules

1. **Updates = GET → merge → PUT full form.** Partial updates wipe fields (e.g. Receipt `ReceivedIn`).
2. **Never delete a live ledger object (Journal/Payment/Receipt) based on inference from a different artifact** (a pre-import TSV, a docstring, a single verified example) — always fetch and log the *specific* live object's full field content first, for every record in the batch, not a sample of one. If deleting in bulk, archive full content (not just keys) before deleting, so a revert doesn't require reconstructing from guesswork.
3. **A script's documented behavioral claim about Manager (e.g. "only Payments clear Balance due") can be wrong or stale** — verify against the live instance (per-PI `balanceDue`, direct SQLite field reads) before relying on it for a fix that touches many records. A sequence of individually-plausible fixes to the same Balance-due problem, each trusting the last one's assumptions instead of re-verifying against the live instance, can compound into a large erroneous overpayment across many invoices before anyone notices — see [reference/invoice-linking.md](reference/invoice-linking.md) for the full failure pattern and how to avoid it.
4. **After any "move records to a different account" operation, verify the move was a true field-level update** (old key/reference no longer exists) rather than a copy that leaves an orphan behind on the original account. Check by searching for the old account's records after the move, not just confirming the new account has the expected count.
5. **Snapshot the Manager business file before any batch of API writes that deletes or bulk-modifies existing records** (not just creates) — `python3 scripts/backup_manager_business.py --business "<Name>" --label <what-youre-about-to-do>`. **Always pass `--business` explicitly whenever more than one `.manager` file exists on the machine** (e.g. multiple companies/entities under one Manager Desktop install) — without it, the script silently backs up whichever file was *most recently modified*, which is not necessarily the business your API calls actually target. Simply opening a different business in the Manager Desktop app bumps its mtime forward, so a stray click elsewhere in the UI can make the wrong file look "newest" at exactly the moment you take a snapshot — the script refuses to guess and errors instead when multiple candidates exist and `--business` is omitted. Manager's own auto-backups can be irregular and stale, so don't rely on them as your only safety net for a risky batch. Creates-only batches (new records with no deletes) are lower risk and don't need one.
6. **Never create a transaction (Receipt/Payment/Journal/Invoice) dated after today's real-world date, even when a source record specifies that date.** A source record can legitimately have a date in what is "the future" relative to when a script happens to run — but creating it anyway is still the wrong call: it can interact unpredictably with current-period reporting, look like an agent data-entry error even when the underlying date is correct, and is exactly the kind of thing to flag for explicit user confirmation rather than create unilaterally. Stop and ask before creating it.
7. Python **stdlib only** for scripted automation — no pandas/openpyxl.
8. **Sign off any Balance Sheet/report claim against a real Manager UI report export** where one is available, not just an API/DB reconstruction — see [reference/live-trial-balance-computation.md](reference/live-trial-balance-computation.md) for exactly what a live-computed figure can and can't be trusted for. `scripts/manager_playwright/export_trial_balance.py` drives Manager Desktop's own web UI (not the API) to download a real PDF via Playwright when a human export isn't available — see that script's own docstring for the UI navigation path and a `mx-datepicker` popup gotcha (dismiss with Tab+Escape, not a click, or it swallows the click and retries for 30s).
9. **When building any matcher between two pools of dated amounts with no shared key (bills vs. reimbursements, bank lines vs. journals, refunds vs. charges), detect a transaction's real shape by which accounts it touches *and* debit/credit direction — never by its type label or account-set alone, and always verify the matcher's own running total against the real account balance, not just individual example matches.** See [reference/reconciliation-matching.md](reference/reconciliation-matching.md) for the full technique set (bounded group matching, corroboration-gated wide windows, causal-direction scoring, same-identity tie-breaking).
10. **Before replicating a multi-line source journal (or creating any new entry) to close a reconciliation gap on one account, check every *other* account it touches individually first — not just the one you're chasing.** Confirmed twice in one session: a 10-line "balance up" journal found missing for account A (via a single-account audit) was applied in full, and 3 of its other 9 lines immediately broke accounts B, C, and D that had been reconciling perfectly — their share of the journal's effect was *already* captured in Manager some other way, so replicating the whole thing double-counted it. Same failure shape, smaller scale, for a single-line fix: relinking an existing suspense-parked payment to the correct invoice (confirmed correct against the source system's own record) still moved a different account's total *away* from the source total, revealing a second, previously-masked discrepancy the first one had been canceling out. **The fix in both cases was to revert immediately** (full field content had been logged before either change, per Golden Rule 2) and re-audit with the corrected data, rather than layer a third guess on top. Treat a reconciliation gate getting *worse* right after a plausible-looking fix as a strong signal to revert and re-investigate, not to explain away — it usually means an offsetting error existed, not that the fix was irrelevant.

## Hard-won Manager facts

- **Bank account ≠ COA account.** Create under Bank and Cash Accounts; Starting balance only appears after Business/Start Date is set. Full mechanics (including COA creation via the REST API): [reference/chart-of-accounts-and-banking.md](reference/chart-of-accounts-and-banking.md).
- **Clearing invoices requires the builtin Accounts payable / receivable / Retained earnings controls** — never a chart-account lookalike, or invoices won't clear and year-end rollover won't target the right account. Full mechanics, the reallocate-then-delete pattern for an already-created duplicate, and how to set a builtin's Code: [reference/chart-of-accounts-and-banking.md](reference/chart-of-accounts-and-banking.md).
- **Manager Trial Balance report's From–To range doesn't mean what it implies** (the export is "As at {To}", cumulative, not period-bounded) — full detail: [reference/live-trial-balance-computation.md](reference/live-trial-balance-computation.md).
- **A builtin AR/AP posting with no Customer/Supplier tag is real data, but the official Trial Balance report excludes it from that account's labeled row**, bucketing it into an unlabeled "Suspense" total instead — the raw ledger is unaffected, only the report's per-code line looks short. Proven, not just argued, by comparing a raw-ledger reconstruction against the source system: exact match. Full mechanism, detection technique, and a related "stale PDF export" gotcha: [reference/live-trial-balance-computation.md](reference/live-trial-balance-computation.md).
- **`AmountsIncludeTax` must be a top-level field on the invoice payload, not nested inside a `Lines[]` entry — placed per-line it is silently dropped.** This was misdiagnosed twice before being pinned down: first documented as "`:false` can silently fail to add tax, so send `:true`"; that was followed but placed the flag inside each line dict, and the resulting `post_form` calls silently dropped it (absent from the form on GET-after-POST), so Manager fell back to exclusive-tax behavior and added the TaxCode's rate **on top** of the given (tax-inclusive) price — a $62.39 bill came back as $68.63 (× 1.1), hitting 29 of 30 invoices in one batch. The fix applied at the time ("send tax-exclusive, omit the flag entirely") avoided that failure but traded it for a subtler one: letting Manager re-derive tax from the exclusive amount can land on a different rounding tie-break than the source system did (confirmed: MYOB rounded `8.675→8.67`, Manager rounds the same `8.675→8.68`), overstating the total by 1c whenever a line's tax happens to fall exactly on a half-cent. **Confirmed 2026-08-12 by direct, disposable-record testing (create, verify, delete) that the flag works correctly as long as it sits at the top level of the payload**, sibling to `Lines`, not inside any line — `{"AmountsIncludeTax": true, "Lines": [{"PurchaseUnitPrice": <tax-inclusive amount>, "TaxCode": <key>, ...}]}`. Verified working on both `POST` (create) and `GET`-merge-`PUT` (update). This is the correct, current guidance — send the tax-**inclusive** unit price with the flag at the top level; it reproduces the source total exactly since Manager doesn't need to re-round anything. Whichever construction you use, **re-fetch the created/updated record's live total and compare against the source figure before trusting the rest of a batch** — a silent misstatement doesn't announce itself any other way. Full incident history: `myob-to-manager-migration`'s [reference/delta-migration.md](../myob-to-manager-migration/reference/delta-migration.md).
- **A chart-of-accounts account deleted and recreated after initial seeding silently orphans any earlier line still pointing at the old key** — full mechanics and the business-wide check: [reference/chart-of-accounts-and-banking.md](reference/chart-of-accounts-and-banking.md).
- **Country-localization tax-code checklists (e.g. Manager's "Australia" extension) can retroactively auto-tag existing untaxed invoice lines and route them to a new, separate builtin-style account** the moment a checklist code is created, with no manual edit needed — and that new code's target account may not be discoverable via the API the same way an ordinary tax code's is. Full mechanics: [reference/tax-codes.md](reference/tax-codes.md); Australian specifics: [reference/tax-au.md](reference/tax-au.md).
- **Manager does not run a year-end close automatically.** Confirm this on your own instance rather than assume it either way — a business's own "End of Year Adjustment"-style journals (rolling current-year earnings into retained earnings, one per fiscal year) may need to be entered explicitly, or the whole equity section stays wrong indefinitely. See [reference/live-trial-balance-computation.md](reference/live-trial-balance-computation.md).
- **A Trial Balance report may compute Retained Earnings rather than just print the ledger balance**, for a cumulative-since-inception export — verify by comparing a raw ledger sum for the RE account against the report's displayed figure. If they differ, the report is folding in cumulative net profit never actually posted to the RE account via any journal — a plain equity-only correcting journal cannot fix this; only zeroing the real P&L accounts year-by-year does. Full mechanism and fix: [reference/live-trial-balance-computation.md](reference/live-trial-balance-computation.md).
- **No working report/summary endpoint may exist via the API at all** on some installs — both `*-view` report endpoints and the full OpenAPI discovery endpoint (`GET /`) can return 401 with an Access Token even when ordinary CRUD endpoints work. Computing a live Trial Balance from Journal/Payment/Receipt/Invoice data directly is the fallback — see [reference/live-trial-balance-computation.md](reference/live-trial-balance-computation.md) for what's exact vs. excluded (ordinary invoice lines with a `TaxCode` hide an internal net/tax split the API never echoes back).
- **`lib_manager_api.py`'s `get(path, **query)` takes pagination params as direct keyword arguments — passing `query={"pageSize": 50, "skip": 50}` as a single dict argument silently fails**, since Python's `**query` collects that into `{"query": {...}}`, which gets serialized as one meaningless literal `query=...` string. The call succeeds (200 OK) and always returns the same first page with no error, so it reads exactly like a server-side pagination bug — it isn't. Call it as `api.get(path, pageSize=50, skip=50)` instead. Any list endpoint response includes `totalRecords`; if a business has more than the default `pageSize` (50, silently capped even when a larger `pageSize` is requested), you must page with `skip` to see the rest — a 50-record list can hide a true count in the hundreds.
- **Builtin AR does cascade — and it can attach the *wrong specific* Receipt to an invoice while still making its balance look perfectly correct.** Manager applies unlinked AR-crediting money oldest-invoice-first, splitting one Receipt's amount across invoice boundaries as needed — reasonable behavior on its own, but dangerous when the underlying Receipt data is incomplete (e.g. one leg of a split payment was never entered): cascade silently "solves" earlier invoices using money that belongs to later ones, and a clean `PaidInFull` status is not proof the right money paid the right invoice. A business-wide "any negative balances/overpayments" check does not catch this. The reliable check is per-*individual-payment-record*, not per-invoice aggregate — see [reference/invoice-linking.md](reference/invoice-linking.md). **Correction, 2026-08-13**: this previously said the AR-side link field "may not be writable via this API at all" — wrong, and the mistake is instructive. The field tried was bare `SalesInvoice`; the real field is **`AccountsReceivableSalesInvoice`** (matching the naming already used by its sibling `AccountsReceivableCustomer`, on the exact same line). Confirmed working end to end on two real records: `GET` → set `Account=builtin AR` + `AccountsReceivableCustomer` + `AccountsReceivableSalesInvoice` → `PUT`, persisted on GET-after-PUT, and the target Sales Invoice's `balanceDue` dropped to `0.00`/`PaidInFull` immediately. Explicit AR linking (never FIFO cascade, for the reasons above) is a viable, working fix path — don't fall back to reconstructing Receipts and trusting cascade as the only option. Same shape as the `AmountsIncludeTax` per-line-vs-top-level mistake and the assumed-but-nonexistent `DebitNote` field elsewhere in this session: a wrong field name silently dropped by the API reads exactly like "not writable" unless you verify with a live GET-after-PUT round trip on the *specific* field name before concluding the API can't do something.
- **A tax code's name is not proof of its rate**, and **Manager only supports one GL account per tax code** (a design to adopt, not route around) — see [reference/tax-codes.md](reference/tax-codes.md) for both, in full.
- **Manager's "Custom theme" feature can be broken or working depending entirely on your exact Desktop build** — verify against your own version before promising or giving up on pixel-parity work. Full detail: [reference/custom-themes.md](reference/custom-themes.md).
- **The REST API never exposes a usable "View this record in the UI" URL** (`edit`/`view` fields on every list/detail response are always `null`), and the web UI's own View link is an undocumented opaque blob not worth reverse-engineering for a per-record link (a wrong guess could silently point at a *different* record). A **filtered list-search link** is safely reconstructable instead, and works identically across every list type — full mechanics, byte template, and the durability caveats (port changes every Manager Desktop launch): [reference/manager-ui-search-links.md](reference/manager-ui-search-links.md).
- **Account columns are usually GUIDs**; discover via an API form GET or one list response, never assume a human-readable code/name is accepted directly by a write endpoint without checking that specific field.
- **`debit-note`/`credit-note` weren't in `lib_manager_api.py`'s `FORM_PATHS`/`LIST_PATHS` at all until 2026-08-12** — added (`debit-note-form`/`debit-notes`, `credit-note-form`/`credit-notes`). A negative-total Purchase transaction is a **Debit Note**, not a Purchase Invoice with a negative amount — see `myob-to-manager-migration`'s [delta-migration.md](../myob-to-manager-migration/reference/delta-migration.md) for the full incident. Debit Note lines use the same shape as Purchase Invoice lines (`PurchaseUnitPrice`, `TaxCode`, top-level `AmountsIncludeTax`) but the amount goes in as its **positive** magnitude — the document type itself already encodes the AP-reducing direction, so a negative amount on top double-negates. The `/debit-notes` **list** endpoint doesn't expose `Reference` on its rows (only key/date/supplier/description/amount) — reading it back needs a per-record `get_form`.
- **A Payment/Receipt line's `PurchaseInvoice` field accepts a Debit Note's key just as readily as a Purchase Invoice's — there is no separate `DebitNote` field.** Tried by analogy with the naming pattern; silently dropped (confirmed via offline SQLite protobuf decode: never persisted). The existing `PurchaseInvoice` field is the one that works for both. A negative document settles via a **Receipt** (money in), not a Payment, matching its own real-world direction — same `Account=builtin AP` + `AccountsPayableSupplier` + `PurchaseInvoice` triple as the Payment-side convention, just on a Receipt.
- **Finding "which live Payment/Receipt/Journal references this specific record's key" is impractical via the REST API at scale** (a full per-record `get_form` scan of ~4000 records times out) **but fast offline via direct SQLite**: every allocation line lives in protobuf top-level field 11 on the `Objects.Content` blob, itself a sub-message whose own fields 2/7/8 are `Account`/`AccountsPayableSupplier`/`PurchaseInvoice` — each a further-nested two-`fixed64` GUID sub-message that `manager_journal_format.guid_msg()` already decodes (wrap in `try/except`, not every wire-type-2 field is actually a GUID sub-message). Scanning every Payment/Receipt's Content this way and comparing decoded field 8 against a target key is a single fast pass — no live API calls, works offline, confirmed by using it to locate the real historical Receipt (`J7822`) that settles an existing negative Purchase Invoice.

## Maintenance

When you learn something **durable and reusable about Manager itself**
(not tied to any particular migration or source system), add it here —
Golden rules / Hard-won facts for a short non-negotiable, `reference/` for
an operational how-to. Write additions as durable, generic knowledge — the
mechanism, the risk, and the mitigation — not as a narrative of how or
when it was discovered on a particular project.

## Agent habits

- Prefer `manager-mcp`'s scoped task tools for routine, single-transaction bookkeeping; reach for direct `lib_manager_api.py` calls for bulk/scripted operations or anything the MCP server's denylist blocks.
- `manager-mcp` is set up and torn down per task, not left standing — see "Complementary tool" above for when to prompt the user to register it and when to remove it again once the task's done.
- For GUID lookup / aged reports: **manager-accounting** CLI; for bulk writes: **lib_manager_api**.
- **Reports/dashboards stay local — do not publish them as claude.ai Artifacts** unless explicitly asked. Write self-contained HTML and open it locally instead. Build any such dashboard as a reusable generator script, not a hand-edited file. A dashboard built around one company's specific accounts/suppliers (e.g. a director-advance reconciliation) is project-instance content, not skill content — see the host project's own `docs/`/`scripts/`, not here.
- **A script in this skill's own `scripts/` is the single canonical copy** — a host project that wants to run it should get there via a **symlink** (`project/scripts/<name>.py -> ../.claude/skills/manager-automation/scripts/<name>.py`), never a hand-copied duplicate. A duplicate drifts (found 2026-08-06: `lib_manager_api.py` and `backup_manager_business.py` had each been copied into a project's `scripts/` and hand-edited independently — one copy silently missing a portability fix the other had). `lib_manager_api.py` specifically resolves `.env` by searching upward from the current working directory (not from its own file location) exactly so it keeps working correctly when symlinked into any project, as long as scripts are invoked with the project root as the working directory.
