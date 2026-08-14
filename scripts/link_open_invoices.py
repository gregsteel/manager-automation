#!/usr/bin/env python3
"""Match unlinked ("Suspense", Account=None) bank-feed Payments/Receipts to
open Purchase/Sales Invoices (and, for callers that supply their own
targets, Debit Notes) and link them explicitly -- the generic engine for
what used to be duplicated between this skill's own `categorize_bank_payments.py`
and myob-to-manager-migration's `link_payments.py` before 2026-08-13.
Nothing here is MYOB-specific: candidate targets are either discovered live
from Manager's own open-invoice lists (this module's own CLI) or supplied
by a caller that sources them some other way (e.g. cross-referenced against
a MYOB harvest -- see myob_delta/link_payments.py, which imports this
module rather than reimplementing the matching engine).

Never uses Manager's FIFO cascade (see invoice-linking.md's documented
overpayment-risk pattern, and the AR-side correction below it) -- every
link sets the builtin control account + party + invoice/debit-note fields
explicitly on one specific record, then re-verifies the live balanceDue.

**AR-side linking is confirmed working, contrary to an older, wrong
finding.** `AccountsReceivableSalesInvoice` (not bare `SalesInvoice`) on a
Receipt line persists correctly and clears the target Sales Invoice's
balance -- see SKILL.md's corrected Hard-won fact, and the module
docstring in myob_delta/link_payments.py for the full incident.

Matching, two techniques, used together:
  - **Combinatorial**: candidates within DATE_WINDOW_DAYS of the target's
    own date, up to GROUP_SIZE_MAX Suspense records, exact-cent sum (per
    reconciliation-matching.md). Covers both an ordinary single-record
    match and a foreign-currency charge that posts as two separate bank
    lines (the charge + a separate transaction-fee line) that only sum to
    the target amount together.
  - **Close-tier** (report-only, never auto-linked): amount within
    CLOSE_TOLERANCE_PCT *and* the party's name shares a distinctive word
    with the bank line's free-text description. For a genuine FX-rate
    difference (the source document's estimate vs. the actual settled
    amount) with no second line to combine -- the mismatch itself may need
    a forex gain/loss adjustment, a judgment call this script won't make.

One shared greedy assignment (see reconciliation-matching.md) across every
combo found, so two different targets sharing an amount (recurring
subscriptions, e.g.) don't both claim the same Suspense record, and a
clean single-record match always outranks a coincidental multi-record one.

Usage (generic CLI -- discovers targets live from Manager, no MYOB):
  python3 scripts/link_open_invoices.py                 # dry-run, last 90 days
  python3 scripts/link_open_invoices.py --days 180
  python3 scripts/link_open_invoices.py --apply          # real writes (exact tier only)
  python3 scripts/link_open_invoices.py --apply \\
      --force-pair 00001064-20260812:<payment_key>       # resolve one ambiguous case

As a library (see myob_delta/link_payments.py for a real caller):
  from link_open_invoices import (
      find_suspense_records, generate_combos, greedy_assign, link_ap, link_ar,
  )
"""
from __future__ import annotations

import argparse
import itertools
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lib_manager_api as API  # noqa: E402

BUILTIN_AP = "dac7ba37-0ccd-45e5-906e-548e6c50df37"
BUILTIN_AR = "d1489e95-bb28-4f5d-b42e-67d3291b3893"
DATE_WINDOW_DAYS = 45
GROUP_SIZE_MAX = 3
CLOSE_TOLERANCE_PCT = 0.10  # 10% -- wide enough for FX drift, corroborated by party-name text below
GENERIC_PARTY_WORDS = {
    "pty", "ltd", "llc", "inc", "co", "the", "and", "group", "media",
    "management", "services", "australia", "international", "holdings",
}


def _d(s: str) -> date:
    return date.fromisoformat(s[:10])


# --------------------------------------------------------------- discovery ---

def find_suspense_records(api: API.ManagerAPI, entity: str, after_date: str) -> list[dict]:
    """Payments or Receipts (entity="payment"/"receipt") dated after
    `after_date` whose only line has Account=None (raw, uncategorized --
    i.e. still sitting in Suspense). Filters on the cheap list-level `date`
    field first so only the recent subset needs a per-record get_form -- a
    full-history scan is thousands of records and times out on a business
    with any real transaction volume."""
    out = []
    all_records = api.list_all(entity)
    recent = [r for r in all_records if (r.get("date") or "") > after_date]
    print(f"[info] {len(all_records)} total {entity}s, {len(recent)} dated after {after_date} -- checking those")
    for r in recent:
        form = api.get_form(entity, r["key"])
        lines = form.get("Lines", [])
        if len(lines) == 1 and lines[0].get("Account") is None:
            out.append({
                "key": r["key"],
                "date": form.get("Date", "")[:10],
                "amount": lines[0].get("Amount"),
                "description": form.get("Description", "") or "",
            })
    return out


def find_unpaid_purchase_invoices(api: API.ManagerAPI) -> list[dict]:
    """Every live Purchase Invoice with a non-zero balanceDue (unpaid or
    partially paid, positive or negative/credit)."""
    out = []
    for p in api.list_all("purchase-invoice"):
        bal = (p.get("balanceDue") or {}).get("value")
        if bal is None or bal == 0:
            continue
        out.append({
            "key": p["key"], "reference": p.get("reference"), "party": p.get("supplier"),
            "date": p.get("issueDate"), "amount": (p.get("invoiceAmount") or {}).get("value"),
            "balance_due": bal,
        })
    return out


def find_unpaid_sales_invoices(api: API.ManagerAPI) -> list[dict]:
    """AR mirror of find_unpaid_purchase_invoices."""
    out = []
    for s in api.list_all("sales-invoice"):
        bal = (s.get("balanceDue") or {}).get("value")
        if bal is None or bal == 0:
            continue
        out.append({
            "key": s["key"], "reference": s.get("reference"), "party": s.get("customer"),
            "date": s.get("issueDate"), "amount": (s.get("invoiceAmount") or {}).get("value"),
            "balance_due": bal,
        })
    return out


# ---------------------------------------------------------------- matching ---

def generate_combos(target_date: date, target_amount: float, pool: list[dict],
                     force_key: str | None = None) -> list[tuple]:
    """Every combo (score, record_list) of up to GROUP_SIZE_MAX items from
    `pool` whose amounts sum exactly (to the cent) to `target_amount`,
    within DATE_WINDOW_DAYS of `target_date`. score = (size, total_distance)
    so a clean single-record match always sorts ahead of a coincidental
    multi-record one."""
    candidates = [r for r in pool if abs((_d(r["date"]) - target_date).days) <= DATE_WINDOW_DAYS]
    if force_key:
        candidates = [r for r in candidates if r["key"] == force_key]
    combos = []
    for size in range(1, min(GROUP_SIZE_MAX, len(candidates)) + 1):
        for combo in itertools.combinations(candidates, size):
            if abs(sum(c["amount"] for c in combo) - target_amount) < 0.01:
                total_dist = sum(abs((_d(c["date"]) - target_date).days) for c in combo)
                combos.append(((size, total_dist), list(combo)))
    return sorted(combos, key=lambda c: c[0])


def greedy_assign(flat: list[tuple]) -> tuple[list, dict]:
    """flat: [(score, claim_key, target_payload, combo), ...] across every
    target. One shared greedy assignment (smallest score first) so a
    record already claimed by a better-scoring combo is simply unavailable
    when a worse one is considered later -- see reconciliation-matching.md."""
    flat = sorted(flat, key=lambda t: t[0])
    claimed_keys: set[str] = set()
    claimed_targets: set[str] = set()
    assignments = []
    contested: dict[str, list] = {}
    for score, claim_key, payload, combo in flat:
        if claim_key in claimed_targets:
            continue
        combo_keys = {c["key"] for c in combo}
        if combo_keys & claimed_keys:
            contested.setdefault(claim_key, []).append((score, combo))
            continue
        claimed_keys |= combo_keys
        claimed_targets.add(claim_key)
        assignments.append((claim_key, payload, combo, score))
    return assignments, contested


def _party_words(name: str) -> set[str]:
    return {
        w.lower() for w in name.replace(",", " ").replace(".", " ").split()
        if len(w) >= 4 and w.lower() not in GENERIC_PARTY_WORDS
    }


def text_corroborates(party_name: str, description: str) -> bool:
    desc_lower = description.lower()
    return any(w in desc_lower for w in _party_words(party_name))


# ------------------------------------------------------------------ linking ---

def link_ap(api: API.ManagerAPI, entity: str, record_key: str, supplier_key: str, target_key: str) -> None:
    """Link one Payment or Receipt to a Purchase Invoice OR a Debit Note --
    same field name (`PurchaseInvoice`) for both target types, confirmed
    2026-08-13 (no separate `DebitNote` field exists; tried, silently
    dropped)."""
    form = api.get_form(entity, record_key)
    form["Lines"][0]["Account"] = BUILTIN_AP
    form["Lines"][0]["AccountsPayableSupplier"] = supplier_key
    form["Lines"][0]["PurchaseInvoice"] = target_key
    api.put_form(entity, record_key, form)


def link_ar(api: API.ManagerAPI, entity: str, record_key: str, customer_key: str, target_key: str) -> None:
    """Link one Payment or Receipt to a Sales Invoice. Confirmed working
    2026-08-13 -- see module docstring; the real field is
    `AccountsReceivableSalesInvoice`, not bare `SalesInvoice`."""
    form = api.get_form(entity, record_key)
    form["Lines"][0]["Account"] = BUILTIN_AR
    form["Lines"][0]["AccountsReceivableCustomer"] = customer_key
    form["Lines"][0]["AccountsReceivableSalesInvoice"] = target_key
    api.put_form(entity, record_key, form)


def resolve_party(api: API.ManagerAPI, cache: dict[str, str | None], name: str, entity: str) -> str | None:
    """entity: "supplier" or "customer". Shared cache dict, caller-owned so
    it can persist across many calls in the same run."""
    cache_key = f"{entity}:{name}"
    if cache_key not in cache:
        r = api.get(f"/{entity}s", pageSize=5, term=name)
        hit = next((s for s in r[f"{entity}s"] if s["name"] == name), None)
        cache[cache_key] = hit["key"] if hit else None
    return cache[cache_key]


def verify_balance(api: API.ManagerAPI, direction: str, target_key: str, target_reference: str) -> str:
    """Re-fetch the just-linked target's live balanceDue by key (not a
    term-search -- unreliable across every entity type, confirmed
    elsewhere in this project) and report OK / STILL DUE. direction "ap"
    checks a Purchase Invoice; "ar" a Sales Invoice; "debit_note" is a
    no-op -- Debit Notes don't expose balanceDue on this API at all
    (confirmed 2026-08-12, list rows only carry
    key/date/supplier/description/amount)."""
    if direction == "debit_note":
        return "linked (Debit Note has no API-visible balance to re-check)"
    check_path = "/purchase-invoices" if direction == "ap" else "/sales-invoices"
    check_key = "purchaseInvoices" if direction == "ap" else "salesInvoices"
    live = api.get(check_path, pageSize=1, term=target_reference)
    row = next((x for x in live[check_key] if x["key"] == target_key), None)
    new_balance = row["balanceDue"]["value"] if row else None
    if new_balance is None:
        return "linked, balanceDue UNKNOWN (re-check manually)"
    return f"linked, balanceDue now {'OK' if new_balance == 0 else f'STILL DUE ${new_balance:,.2f}'}"


def link(api: API.ManagerAPI, direction: str, entity: str, record_key: str, party_key: str, target_key: str) -> None:
    """direction "ap" and "debit_note" both use link_ap (same field shape,
    see its own docstring); "ar" uses link_ar."""
    if direction == "ar":
        link_ar(api, entity, record_key, party_key, target_key)
    else:
        link_ap(api, entity, record_key, party_key, target_key)


# --------------------------------------------------------------------- CLI ---

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="write exact-tier links (close tier is always report-only)")
    ap.add_argument("--days", type=int, default=90, help="only consider bank lines dated in the last N days")
    ap.add_argument("--force-pair", action="append", default=[],
                     help="invoice_reference:record_key, resolves one ambiguous match")
    args = ap.parse_args()
    force_pairs = dict(p.split(":", 1) for p in args.force_pair)

    api = API.ManagerAPI()
    since = (date.today() - timedelta(days=args.days)).isoformat()

    unpaid_pi = find_unpaid_purchase_invoices(api)
    unpaid_si = find_unpaid_sales_invoices(api)
    print(f"[info] {len(unpaid_pi)} unpaid Purchase Invoices, {len(unpaid_si)} unpaid Sales Invoices")

    suspense_payments = find_suspense_records(api, "payment", since)
    suspense_receipts = find_suspense_records(api, "receipt", since)
    print(f"[info] {len(suspense_payments)} uncategorized Payments, {len(suspense_receipts)} uncategorized Receipts")

    flat = []  # (score, claim_key, target, combo, direction)
    close_candidates = []  # (target, record, direction) -- report only
    no_candidates = []  # (target, direction)

    for targets, pool, direction in ((unpaid_pi, suspense_payments, "ap"), (unpaid_si, suspense_receipts, "ar")):
        for t in targets:
            # Prefixed so a Purchase Invoice and Sales Invoice reference
            # that happen to be the same literal string (both are ordinary
            # Manager References, no cross-type uniqueness guarantee) can't
            # collide as the same greedy_assign() claim key.
            claim_key = f"{direction.upper()}:{t['reference']}"
            target_amount = abs(t["balance_due"])
            t_date = _d(t["date"]) if t["date"] else None
            if t_date is None:
                continue
            combos = generate_combos(t_date, target_amount, pool, force_pairs.get(t["reference"]))
            if combos:
                flat.extend((score, claim_key, t, combo, direction) for score, combo in combos)
                continue
            # No exact combo -- try the close tier (single record only).
            found_close = False
            tolerance = target_amount * CLOSE_TOLERANCE_PCT
            for r in pool:
                amt = abs(r["amount"])
                if amt == target_amount:
                    continue  # would have matched exactly above; date window just failed
                if abs(amt - target_amount) <= tolerance and text_corroborates(t["party"] or "", r["description"]):
                    close_candidates.append((t, r, direction))
                    found_close = True
            if not found_close:
                no_candidates.append((t, direction))

    assignments, contested = greedy_assign([(score, key, tgt, combo) for score, key, tgt, combo, _dir in flat])
    # direction lookup for the assigned claim_keys (flat entries share claim_key 1:1 with direction here)
    direction_by_key = {key: d for _, key, _, _, d in flat}
    claimed = {k for k, _, _, _ in assignments}

    for t, direction in no_candidates:
        kind = "Payment" if direction == "ap" else "Receipt"
        print(f"[no-match] {t['reference']}  ${t['balance_due']:,.2f}  -- no combination of unlinked {kind}s "
              f"(up to {GROUP_SIZE_MAX}) sums to this amount")

    party_cache: dict[str, str | None] = {}
    linked = 0

    for ref, target, combo, score in sorted(assignments, key=lambda a: a[0] or ""):
        direction = direction_by_key[ref]
        party_name = target["party"]
        party_entity = "supplier" if direction == "ap" else "customer"
        party_key = resolve_party(api, party_cache, party_name, party_entity)
        if not party_key:
            print(f"[skip] {ref}: no {party_entity.title()} key for {party_name!r}")
            continue

        tag = "" if len(combo) == 1 else f"  ({len(combo)} records)"
        combo_desc = "; ".join(f"{c['key']} dated {c['date']} ${c['amount']:.2f} {c['description'][:40]}" for c in combo)
        print(f"{'[APPLY]' if args.apply else '[DRY-RUN]'} {target['reference']} [{direction}]  ${target['balance_due']:,.2f}{tag}  -> {combo_desc}")

        if args.apply:
            entity = "payment" if direction == "ap" else "receipt"
            for rec in combo:
                link(api, direction, entity, rec["key"], party_key, target["key"])
            print(f"           -> {verify_balance(api, direction, target['key'], target['reference'])}")
        linked += 1

    for claim_key, alts in contested.items():
        if claim_key in claimed:
            continue
        bare_ref = claim_key.split(":", 1)[1]
        print(f"[ambiguous] {bare_ref}  -- every candidate already claimed by a closer-matching target, "
              f"pass --force-pair {bare_ref}:<key> to override:")
        for score, combo in sorted(alts):
            desc = " + ".join(f"{c['description'][:30]}(${c['amount']:.2f})" for c in combo)
            print(f"             size={score[0]} dist={score[1]}  {desc}")

    if close_candidates:
        print(f"\n[review] {len(close_candidates)} close-but-not-exact match(es) -- amount within "
              f"{CLOSE_TOLERANCE_PCT:.0%} and party name corroborated by the bank description, "
              f"but NOT auto-linkable (mismatch may need a forex gain/loss line -- your call):")
        for t, r, direction in close_candidates:
            diff = abs(r["amount"]) - abs(t["balance_due"])
            print(f"    {t['reference']}  {t['party']}  target ${t['balance_due']:,.2f}  "
                  f"vs record ${r['amount']:,.2f} (diff ${diff:+,.2f})  key={r['key']}  "
                  f"{r['date']}  {r['description'][:50]}")

    print(f"\n[summary] linked={linked}  ambiguous={len([r for r in contested if r not in claimed])}  "
          f"close_for_review={len(close_candidates)}  no_match={len(no_candidates)}")
    if not args.apply:
        print("[dry-run] no writes made -- pass --apply to link the exact-tier matches shown above")
    return 0


if __name__ == "__main__":
    sys.exit(main())
