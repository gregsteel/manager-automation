#!/usr/bin/env python3
"""Find every live ledger line still referencing a chart-of-accounts key
that no longer exists -- i.e. the account was deleted and recreated (or
consolidated onto a builtin control account) at some point after the
initial COA seed, silently orphaning any earlier PI/Journal/Payment/
Receipt/Sales-Invoice line that pointed at the old key. See
reference/chart-of-accounts-and-banking.md "A deleted-and-recreated
account silently orphans..." for the full mechanism and worked example.

`out/manager/chart_of_accounts_seeded.tsv` (written once, at COA seed
time) is the only record of what key each code originally had -- compare
it against the live `/chart-of-accounts` to find every code whose key
changed, then scan every document type for lines still using the old one.

Skill-local, portable copy: expects `out/manager/` under the current
working directory (run from the project root), not relative to this
file's own location.

Usage:
  python3 scripts/find_orphaned_account_refs.py
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lib_manager_api as API  # noqa: E402

ROOT = Path.cwd()
SEEDED_TSV = ROOT / "out" / "manager" / "chart_of_accounts_seeded.tsv"


def dead_keys(api: API.ManagerAPI) -> dict[str, tuple[str, str]]:
    seeded = {}
    with SEEDED_TSV.open() as f:
        for row in csv.DictReader(f, delimiter="\t"):
            code = row.get("code") or row.get("Code")
            key = row.get("manager_key") or list(row.values())[-1]
            seeded[code] = key

    live = api.get("/chart-of-accounts", pageSize=500)["chartOfAccounts"]
    live_by_code = {a["code"]: a["key"] for a in live if a.get("code")}

    out = {}
    for code, seed_key in seeded.items():
        live_key = live_by_code.get(code)
        if live_key and live_key != seed_key:
            out[seed_key] = (code, live_key)
    return out


def scan_lines(api: API.ManagerAPI, dead: dict[str, tuple[str, str]], kind: str, form_kind: str,
               list_kind: str, amount_fn) -> list[dict]:
    found = []
    items = api.list_all(list_kind)
    print(f"[info] scanning {len(items)} {kind}...")
    for i, item in enumerate(items):
        form = api.get_form(form_kind, item["key"])
        for line in form.get("Lines", []):
            acc = line.get("Account")
            if acc in dead:
                code, live_key = dead[acc]
                found.append({
                    "kind": kind, "key": form.get("Key"), "reference": form.get("Reference"),
                    "date": form.get("Date"), "orphaned_code": code, "amount": amount_fn(line),
                    "line_description": line.get("LineDescription"),
                })
        if (i + 1) % 500 == 0:
            print(f"  ...{i + 1}/{len(items)}")
    return found


def main() -> int:
    api = API.ManagerAPI()
    dead = dead_keys(api)
    print(f"[info] {len(dead)} accounts have a different key today than at seed time:")
    for seed_key, (code, live_key) in dead.items():
        print(f"  {code}  seed={seed_key}  live={live_key}")

    all_found = []
    all_found += scan_lines(api, dead, "Journal", "journal", "journal-entry",
                             lambda l: (l.get("Debit") or 0) - (l.get("Credit") or 0))
    all_found += scan_lines(api, dead, "Payment", "payment", "payment", lambda l: l.get("Amount") or 0)
    all_found += scan_lines(api, dead, "Receipt", "receipt", "receipt", lambda l: -(l.get("Amount") or 0))
    all_found += scan_lines(api, dead, "PurchaseInvoice", "purchase", "purchase-invoice",
                             lambda l: (l.get("Qty", 1) or 1) * (l.get("PurchaseUnitPrice", 0) or 0))
    all_found += scan_lines(api, dead, "SalesInvoice", "sales", "sales-invoice",
                             lambda l: -(l.get("Qty", 1) or 1) * (l.get("SalesUnitPrice", 0) or 0))

    print(f"\n[result] {len(all_found)} orphaned lines found across all document types")
    by_code: dict[str, float] = {}
    for f in all_found:
        by_code[f["orphaned_code"]] = by_code.get(f["orphaned_code"], 0.0) + f["amount"]
        print(f"  {f['kind']:15s} ref={f['reference']!s:20s} date={f['date']} "
              f"orphaned_code={f['orphaned_code']:8s} amount={f['amount']:>12,.2f}  {f['line_description'] or ''}")

    print("\n[summary] total orphaned amount by originally-coded account:")
    for code, total in sorted(by_code.items()):
        print(f"  {code}  {total:,.2f}")

    out_dir = ROOT / "out" / "manager"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "orphaned_account_refs.json").write_text(json.dumps(all_found, indent=2, default=str))
    print(f"\n[ok] wrote {out_dir / 'orphaned_account_refs.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
