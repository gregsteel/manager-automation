#!/usr/bin/env python3
"""Snapshot the live .manager business file before a risky batch of API writes.

SKILL.md Golden rule 10: snapshot before any batch that deletes or
bulk-modifies existing records. Creates-only batches are lower risk and
don't strictly need one, but it's cheap enough to run anyway for large
batches (thousands of records) since Manager's own auto-backups are
irregular.

Usage:
  python3 scripts/backup_manager_business.py --business "Your Business" [--label what-youre-about-to-do]

If more than one .manager business file exists on this machine, omitting
--business silently picks whichever was MOST RECENTLY MODIFIED -- which can
be a different business than the one you're actually working on via the API
(e.g. simply opening another business in the Manager Desktop app bumps its
mtime forward). Always pass --business explicitly when more than one
business file exists.
"""
from __future__ import annotations

import argparse
import shutil
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import manager_journal_format as MF  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", default=None)
    ap.add_argument("--business", default=None, help="Business name, required if more than one .manager file exists")
    args = ap.parse_args()

    base = Path.home() / "Documents" / "Manager.io" / "Businesses"
    candidates = sorted(base.glob("*.manager"))
    if len(candidates) > 1 and not args.business:
        names = ", ".join(repr(c.stem) for c in candidates)
        print(f"[error] multiple business files found ({names}) -- pass --business to disambiguate. "
              f"Without it, the most recently modified file is picked silently, which may not be the "
              f"business you intend (e.g. just opening a different business in Manager Desktop bumps its mtime).")
        return 1

    src = MF.resolve_manager_db(business_name=args.business)
    ts = datetime.now().strftime("%Y%m%dT%H%M%S")
    suffix = f".bak-{ts}" + (f"-{args.label}" if args.label else "")
    dst = Path(str(src) + suffix)
    shutil.copy2(src, dst)
    print(f"[ok] backed up {src} -> {dst}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
