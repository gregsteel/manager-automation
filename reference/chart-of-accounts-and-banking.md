# Chart of accounts, builtin controls, and bank/cash accounts

Manager mechanics for creating and managing the chart of accounts, the
builtin AR/AP/Retained-earnings controls, and Bank-and-Cash accounts —
independent of any particular source system being migrated from.

## Chart of accounts — no Batch Create in the UI

Manager **Settings → Chart of Accounts** has no Batch Create. Two paths:

### SQLite/protobuf (legacy, still works)

Writing protobuf rows directly into the `.manager` SQLite `Objects` table
(Manager must be quit first). Manager 26.4 uses different Code fields by
type — **f17** on balance-sheet accounts, **f11** (+ f10 sort, f14=1) on
P&L. Using the BS layout for P&L makes invoice Account dropdowns show
GUIDs instead of names.

### COA via REST API (lower-friction, no SQLite/quit step needed)

- `POST /balance-sheet-account-form` / `POST /profit-and-loss-statement-account-form`
  create accounts. `POST /balance-sheet-group-form` /
  `POST /profit-and-loss-statement-group-form` create headings.
- **Balance Sheet placement** (Assets/Liabilities/Equity) is a hardcoded
  sentinel GUID on the `Group` field of the account or group — not
  discoverable via any GET (the API never echoes it back) and not derivable
  from the account Code. Found by creating one throwaway Group per section
  in the UI and reading its raw SQLite `Content` blob directly (`Objects`
  table, same DB the old protobuf reader used). The GUID is stored as two
  fixed64 (wire type 1) sub-fields on protobuf field 3; decode as
  `uuid.UUID(bytes_le=raw[1:9]+raw[10:18])`, and when *writing* via the API,
  pass that same string back as the `Group` value (round-trips correctly —
  verified byte-for-byte). Confirmed sentinels (same across businesses on
  this Manager version, but re-verify per install by creating one throwaway
  Group and decoding — do not assume these are universal):
  - Assets: `4c05c221-ca57-4c7c-be62-115669302ed4`
  - Liabilities: `ed5a19f6-12c5-45cc-b4b7-4e79f7ef50bc`
  - Equity: `9275ff4c-4cff-41d0-b7b5-f31c783f03d8`
- **Profit and Loss placement has no equivalent sentinel/enum.** It's a
  flat, manually-ordered list — "Income" and "Less: Expenses" are just
  ordinary user-created Groups (their own generated key, not a fixed
  constant), and a "New Total" row inserts a subtotal (e.g. "Net profit
  (loss)") at whatever position it's created. To map a source system's P&L
  classes (Income/Cost of Sales/Expense/Other Income/Other Expense), create
  one Group per class via `profit-and-loss-statement-group-form` (reusing
  the default "Income"/"Less: Expenses" where a class matches) and point
  each account's `Group` field at that Group's own key — no sentinel
  decoding needed for P&L.
- Without a `Group` field set at all, a Balance Sheet account silently lands
  under **Equity → Uncategorized** regardless of its code — always set
  `Group` explicitly.

## A deleted-and-recreated account silently orphans any earlier line still pointing at the old key

A chart-of-accounts account that gets deleted and recreated after initial
seeding (a different object, new key, same code/name) leaves any earlier
Journal/Payment/Receipt/Purchase-Invoice/Sales-Invoice line still pointing
at the *old* key silently orphaned — not an error, not visible in
`/transactions`, a live TB reconstruction, or any per-account audit, because
nothing can resolve the dead key to a displayable account;
`GET /balance-sheet-account-form/<dead-key>` and the P&L equivalent both
404.

**To check for this business-wide**: diff every code's seed-time key
against its current live key (`GET /chart-of-accounts`) — any mismatch is a
candidate — then scan every Journal/Payment/Receipt/Purchase-Invoice/
Sales-Invoice line for the old key. A key change alone doesn't imply
damage, only creates the possibility — always scan to confirm. Fix is a
one-field GET-merge-PUT (repoint `Lines[n].Account` to the live key) —
cross-check any existing Payment/Journal already linked via
`PurchaseInvoice`/`AccountsPayableSupplier` first (a record already showing
`balanceDue: 0` before you've touched anything means something already
satisfies it — find out what before creating a new payment).

## Builtin AR/AP/Retained-earnings controls

| Purpose | Use |
|---|---|
| Clear Sales Invoices | Builtin AR (`d1489e95-…`) + customer + invoice |
| Clear Purchase Invoices | Builtin AP (`dac7ba37-…`) + supplier + invoice |
| Retained earnings | Builtin RE (`74dfd025-…`) — the only account Manager rolls P&L into at year-end |

**Never seed a manual/duplicate chart row for AR, AP, or Retained
Earnings** — Manager will not clear invoices against a chart lookalike,
and RE year-end rollover only ever targets the builtin. A seeder with no
name-match guard will blindly create plain chart accounts for rows named
"Accounts receivable", "Accounts payable", or "Retained earnings" (from
whatever source data it's reading) alongside the builtin controls that
already exist — every downstream receipt/payment/journal touching those
chart codes then splits real balances away from the builtin controls
Manager actually uses for invoice clearing and aged reports, invisible
until a reconciliation gate. **A builtin control's Code field can be set to
match a source system's own account code** — there is no known API
endpoint to do this (every plausible `*-form` name 404s), so it stays
UI-only (Settings → the builtin control → Code); once set, ordinary code
lookups (`load_account_guids()`-style helpers) resolve it like any other
account.

**If a duplicate chart account already got created** before a name-match
guard existed: reallocate every live Payment/Receipt/Journal/Purchase-
Invoice/Sales-Invoice line from the chart duplicate to the builtin
control, then delete the emptied chart account (`consolidate_builtin_ar_ap_re.py`-style
reallocate-then-delete pattern).

## Bank account ≠ chart-of-accounts row

A Balance Sheet account (however named/coded) does **not** enable
statement import or an Actual balance. Create **Bank and Cash Accounts →
New** with the matching code/name; delete or stop using any duplicate
chart-only row created by mistake.

**Reclassifying after the fact (once transactions already reference the
wrong-typed account) is expensive** — Manager treats Bank-and-Cash as a
distinct object type from ordinary chart accounts, so an in-place type
change isn't possible:

- **Dormant accounts** (0 live references anywhere — checked across every
  Payment/Receipt/Transfer/Journal Entry) are a simple 2-step
  delete-then-recreate.
- **Accounts with real history** need every referencing record converted
  first: an Inter-Account-Transfer between the real bank and the fake one
  becomes a Payment or Receipt (whichever direction) with the fake account
  as a plain `Lines[]` entry; an existing Payment/Receipt that used the
  fake account as `PaidFrom`/`ReceivedIn` becomes a Journal Entry (since a
  Journal Entry line can reference *any* account, not just a bank) with one
  extra Debit/Credit line for the reclassified account replacing the old
  `PaidFrom`/`ReceivedIn` role; `AccountsPayableSupplier`/`PurchaseInvoice`
  sub-fields carry through unchanged. Verify afterward by independently
  recomputing each new account's balance from its converted records and
  confirming it matches the pre-conversion figure to the cent, plus
  confirming the real bank accounts' balances are bit-for-bit unchanged.

### Secondary bank accounts need `/inter-account-transfer-form`, not a plain line

A Payment/Receipt `Lines[].Account` pointing at another Manager
bank-and-cash-account does not move that account's balance — Manager
accepts it silently (no error, no validation), but only the
`PaidFrom`/`ReceivedIn` side of a Payment/Receipt is tracked as real bank
movement; a bank-type account referenced as a plain line item is a dead
end. This surfaces as a reconciliation gap: the operating bank account can
match perfectly while a secondary bank-type account (a savings sweep, for
example) stays frozen at its opening balance despite transactions that
should have moved it.

**Fix: use `/inter-account-transfer-form` instead** whenever a
transaction's two "sides" are both Manager bank-and-cash-accounts (not
just the operating bank). Its amount fields are **`DebitAmount` and
`CreditAmount`** (both set to the same transfer amount) — `Amount`,
`Total`, `TransferAmount`, `Value`, `PaidAmount`/`ReceivedAmount`, and half
a dozen other guesses are all silently accepted and dropped (POST returns
200, the field is simply absent from the echoed form, zero balance effect)
— found only by brute-force probing since neither the API nor
third-party documentation describes it.

## Start Date vs Lock Date vs Starting balance

| Setting | Where | Effect |
|---|---|---|
| **Start Date** | Business Edit | Books begin; unlocks **Starting balance** on bank accounts |
| **Lock Date** | Business Edit | Blocks edits before that date — **not** the same thing |
| **Starting balance** | Edit bank account | Only appears after Start Date is set |

If Starting balance is missing: you are looking at Lock Date, or Start
Date is unset. Workaround: post a **Receipt** dated on/before Start Date
into the bank for the opening amount, then proceed (or set Starting
balance once the field appears).
