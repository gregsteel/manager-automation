#!/usr/bin/env python3
"""Full AP picture for one supplier: every Purchase Invoice and every
Payment/Journal line referencing them, to find cascade-masked gaps (a
supplier showing 'Overpaid' almost always means a missing invoice is
letting a real payment cascade onto the wrong one -- see
reference/invoice-linking.md's "genuinely missing invoice" section).

Usage:
  python3 scripts/audit_supplier_ap.py "<supplier name>"
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lib_manager_api as API  # noqa: E402

BUILTIN_AP = "dac7ba37-0ccd-45e5-906e-548e6c50df37"


def main() -> int:
    if len(sys.argv) != 2:
        print('Usage: python3 scripts/audit_supplier_ap.py "<supplier name>"')
        return 1
    name = sys.argv[1]

    api = API.ManagerAPI()
    r = api.get("/suppliers", pageSize=10, term=name)
    if not r["suppliers"]:
        print(f"[error] no supplier matching {name!r}")
        return 1
    supplier = r["suppliers"][0]
    supplier_key = supplier["key"]
    print(f"Supplier: {supplier['name']}  AP={supplier['accountsPayable']['value']:,.2f}  status={supplier['status']}")

    pr = api.get("/purchase-invoices", pageSize=200, term=name)
    pis = sorted(pr["purchaseInvoices"], key=lambda p: p["issueDate"])
    print(f"\n{len(pis)} Purchase Invoices:")
    total_invoiced = 0.0
    for pi in pis:
        total_invoiced += pi["invoiceAmount"]["value"]
        print(f"  {pi['issueDate']}  {pi['reference']:25s} amount={pi['invoiceAmount']['value']:>10,.2f}  "
              f"balanceDue={pi['balanceDue']['value']:>10,.2f}  {pi['status']}")
    print(f"Total invoiced: {total_invoiced:,.2f}")

    print("\nPayment/Journal lines referencing this supplier's builtin AP:")
    total_paid = 0.0
    count = 0
    for kind, list_kind, form_kind, amt_fn in [
        ("Payment", "payment", "payment", lambda l: l.get("Amount", 0)),
        ("Journal", "journal-entry", "journal", lambda l: (l.get("Debit") or 0) - (l.get("Credit") or 0)),
        ("Receipt", "receipt", "receipt", lambda l: -(l.get("Amount") or 0)),
    ]:
        for p in api.list_all(list_kind):
            form = api.get_form(form_kind, p["key"])
            for line in form.get("Lines", []):
                if line.get("AccountsPayableSupplier") == supplier_key:
                    amt = amt_fn(line)
                    total_paid += amt
                    count += 1
                    print(f"  {kind:8s} {form.get('Date')}  ref={form.get('Reference')}  "
                          f"amount={amt:>10,.2f}  PI={line.get('PurchaseInvoice')}")
    print(f"\n{count} lines, total paid/cleared: {total_paid:,.2f}")
    print(f"\nDiff (invoiced - paid): {total_invoiced - total_paid:,.2f}  "
          f"(should be ~0; matches live AP {supplier['accountsPayable']['value']:,.2f} if AP sign is Total Paid - Total Invoiced)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
