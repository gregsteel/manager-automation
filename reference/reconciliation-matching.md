# Matching two pools of dated dollar amounts with no shared key

A recurring shape in bookkeeping automation: you have a pool of amounts one
party is owed (bills funded personally, contributions, advances) and a pool
of amounts already paid back (reimbursement transfers), both sourced from a
general ledger export with **no foreign key linking the two** — nothing
says "this specific payment settles that specific debt." You have to infer
the pairing from date proximity, exact amount equality, and description
text alone. This came out of building a director-advance reconciliation
dashboard (a company-specific instance, not part of this skill — see that
project's own `docs/`), but the matching techniques below are generic and
apply to any two-pool reconciliation problem: bank-statement-line-to-journal
matching, refund-to-original-charge matching, or the AR/AP problems in
[invoice-linking.md](invoice-linking.md).

## Detect a transaction's real shape by which accounts it touches and which side is debit/credit — never by its type label

A source ledger's own transaction-type field (`General journal`, `Bill
payment`, `Spend money`, `Receive money`, ...) is **not a reliable
discriminator of what a transaction structurally represents.** The same
real-world event (e.g. "an advance funded a bill") can be typed multiple
different ways across otherwise-identical entries, and unrelated events can
share a type. Detect shape by the **set of account codes a transaction
touches**, not its type.

**The account-code set alone is still not enough — direction matters too.**
Two transactions can touch the exact same two accounts and mean opposite
things: crediting account A / debiting account B is a funding event;
debiting A / crediting B is that funding event's own reversal (e.g. a
supplier refund applied straight back against the same two accounts,
instead of through a bank). A shape-detection function that checks only
`codes == {"X", "Y"}` will silently classify both directions as the same
event — producing a phantom duplicate of one and making the true reversal
invisible to every downstream matching step that assumed it already knew
about "the two-account-X-Y shape." Always assert which line is debit and
which is credit as part of the shape check, not just which accounts appear:

```python
def is_funding_shape(lines) -> bool:
    codes = {x["code"] for x in lines}
    if codes != {"A", "B"}:
        return False
    b_lines = [l for l in lines if l["code"] == "B"]
    return all(l["debit"] for l in b_lines)   # not just "B" in codes

def is_reversal_shape(lines) -> bool:
    codes = {x["code"] for x in lines}
    if codes != {"A", "B"}:
        return False
    b_lines = [l for l in lines if l["code"] == "B"]
    return all(l["credit"] for l in b_lines)  # exact mirror
```

A transaction can also legitimately touch one of the two "expected" accounts
and something else entirely (an expense account, Accounts Payable, instead
of a bank) while still representing the same kind of real-world event as a
plain bank transfer, for matching purposes. Don't hard-code "the other side
is always the bank" — a shape check keyed on the account that matters (here,
the liability/advance account) plus an exclusion list for the shapes already
handled elsewhere generalizes better than an inclusion list of every account
that might legitimately appear on the other side.

## Bounded combinatorial group matching, not general subset-sum

Real reconciliation needs one-to-many and many-to-one matches (several small
debts summing to one lump-sum reimbursement, or vice versa), not just 1:1.
General subset-sum over an unbounded pool is exponential and will also
produce coincidental false-positive matches as the search space grows.
Bound the *candidate pool* before generating combinations — not the
combination size:

- Prune to the **N nearest-by-date items** before calling
  `itertools.combinations` (`GROUP_CANDIDATE_POOL`-style constant, e.g. 15).
  This is the only bound actually needed for tractability; capping
  combination *size* on top of an already-pruned pool doesn't add safety,
  it just blocks real large groups (e.g. a 9-item genuine match) for no
  benefit.
- **Exact-cent equality for group sums, not a float tolerance.** A
  tolerance like `< 0.02` is fine for a single pair but becomes a real bug
  once you're summing several amounts — two multi-item sums genuinely one
  cent apart can both pass a loose tolerance and produce a wrong match.
  Compare `round(amount * 100)` integers, zero tolerance.
- **A same-supplier/same-identifier cluster needs its own search pass,
  independent of date-proximity pruning.** Repeated payments to the exact
  same counterparty, spread across a busy ledger with many closer-dated
  unrelated transactions in between, can rank outside the nearest-by-date
  pool entirely and never reach the combination search — even though three
  or more identical-text items summing exactly to a target is strong
  corroboration on its own, with no date-window requirement needed. Run a
  second pass that clusters eligible items by exact description/identifier
  text first, then searches combinations only *within* each cluster (cheap,
  since real clusters are small even when the overall window is wide).

## A wider date window needs its own corroboration signal, not just a bigger number

Widening how far apart two candidates can be and still match makes
coincidental collisions **more** likely, not less — more candidates fall
inside the net, so pure combinatorics produce more accidental exact-sum
matches. Don't validate a widened window by match *count* alone; check the
actual output. A window is trustworthy at a distance beyond the "tight"
default only when a **second, independent signal** also holds:

- an exact amount match **and** either a specific text overlap between the
  two descriptions (a distinctive shared term — a company name, a specific
  reference — not a generic word that coincidentally overlaps) **or**
  proximity within a much tighter default window.
- Check both directions of any asymmetric text-match function (`match(a,b)`
  and `match(b,a)`) — neither side of an arbitrary pair is more "canonical"
  than the other the way a known supplier name is against a free-text
  description.

## Score candidates on causal direction, not just absolute date distance

When more than one plausible pairing exists for the same amount, prefer the
one where payment precedes reimbursement in the expected real-world order.
Plain `abs(date_diff)` scores a reimbursement recorded 10 days *before* its
own funding identically to one 10 days *after* — but the reversed order is
implausible and should rank behind an equally-distant, correctly-ordered
alternative:

```python
def causal_gap(earlier_dt, later_dt):
    gap = (later_dt - earlier_dt).days
    return gap if gap >= 0 else abs(gap) * 3  # penalize reversed order
```

Keep this separate from the *validity* gate (the window/corroboration check
above) — causal scoring only ranks among candidates that already passed
that gate, it doesn't loosen it.

## One shared greedy assignment across every pair-shape, not separate passes

Generate every candidate pairing — 1:1, bundle, group, same-identifier
cluster — into **one combined list**, sort by score descending, and assign
greedily with conflict-skipping (each item can only be claimed once,
regardless of which search pass found it). This is what makes a
well-scoring-but-wrong candidate lose automatically: if one of its members
already has a better-scoring claim elsewhere in the *same* shared
assignment, that member is unavailable by the time the wrong candidate is
considered, and the wrong candidate is skipped on conflict — no explicit
"is this candidate actually right" check needed. Running each shape as a
separate pass instead (matching all 1:1 pairs first, then all groups) loses
this self-correction: a coincidentally-valid-looking group can steal a
member that a later, correct pass would have wanted.

## Same-amount, same-identity ties: pick one, flag it, use natural elimination

When several remaining candidates tie on exact amount, "unresolved" is the
right answer only if they're genuinely different real-world identities —
if every tied candidate is otherwise the **same identity** (four identical
invoices from one supplier, indistinguishable in the source data down to a
missing per-line date), picking one (stable order, e.g. sorted by an
identifying reference so re-runs are deterministic) and flagging it as
`ambiguous` is safe and more useful than refusing to resolve at all — the
uncertainty is purely cosmetic (which specific record a line refers to), not
financial (which real-world party the money involves). As sibling
candidates get consumed one at a time, the **last** one in an N-way tie
naturally resolves with genuine certainty (only one is left) — so an N-way
tie produces N-1 flagged-ambiguous picks and one certain one, not N
ambiguous picks.

## A leftover from a pairing search needs a visible fallback, not silent omission

A candidate that's *eligible* for a matching pass (pooled for pairing search)
but never actually finds a partner needs its own explicit "show it anyway,
unpaired" path — the same one used for a leftover item on the simpler 1:1
side of the problem. Silently dropping unpaired-but-eligible candidates
undercounts the truth without erroring, and the gap only surfaces if
someone happens to reconcile the tool's own output total against the real
underlying balance (see the check below) — it does not fail loudly on its
own.

## Verify the reconciliation tool's own total against the real balance, not just individual matches

Spot-checking specific known-good and known-bad example matches (does the
algorithm find the ones a human expects, does it avoid the ones it
shouldn't) catches *wrong matches* but not *silent omissions* — an item
that never enters the matching pool at all doesn't show up as a wrong
answer, it just doesn't show up. After any change to a matching algorithm,
additionally sum every remaining/unresolved item's net effect and compare
it against the real total balance of the account being reconciled (from the
source ledger directly, or a live report). If the two don't agree to the
cent, something is being double-counted or silently dropped somewhere in
the pipeline — a different, cheaper class of bug than a wrong pairing, and
one that spot-checking individual examples will never catch on its own.
