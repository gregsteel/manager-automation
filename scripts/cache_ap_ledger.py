#!/usr/bin/env python3
"""One-time (well, re-run-as-needed) cache of every Payment/Journal/Receipt
form's full content to a local JSON file, keyed by kind+key. Repeatedly
re-scanning all business records per supplier lookup (audit_supplier_ap.py,
manual link scripts) is slow and can time out -- this cuts that to one full
scan, then instant local lookups.

Skill-local, portable copy: expects `out/manager/` under the current
working directory (run from the project root), not relative to this
file's own location.

Usage:
  python3 scripts/cache_ap_ledger.py                # build/refresh the cache
  python3 -c "from cache_ap_ledger import load; d=load(); ..."  # use it
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lib_manager_api as API  # noqa: E402

CACHE_PATH = Path.cwd() / "out" / "manager" / "ap_ledger_cache.json"


def build(api: API.ManagerAPI) -> list[dict]:
    out = []
    for kind, list_kind, form_kind in [
        ("Payment", "payment", "payment"),
        ("Journal", "journal-entry", "journal"),
        ("Receipt", "receipt", "receipt"),
    ]:
        items = api.list_all(list_kind)
        print(f"[info] caching {len(items)} {kind}...")
        for i, item in enumerate(items):
            form = api.get_form(form_kind, item["key"])
            out.append({"kind": kind, "key": item["key"], "form": form})
            if (i + 1) % 500 == 0:
                print(f"  ...{i + 1}/{len(items)}")
    return out


def load() -> list[dict]:
    return json.loads(CACHE_PATH.read_text())


def main() -> int:
    api = API.ManagerAPI()
    records = build(api)
    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    CACHE_PATH.write_text(json.dumps(records))
    print(f"[ok] wrote {CACHE_PATH} ({len(records)} records)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
