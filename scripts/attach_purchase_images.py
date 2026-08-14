#!/usr/bin/env python3
"""Attach receipt images to Manager Purchase Invoices after Batch Create.

Ops: myob-to-manager-migration/reference/manager-import.md §2. Design: myob-to-manager-migration/specs/001-manager-import.md.

Manager stores transaction images in the Images table with Key = invoice Key
(confirmed against the sample PI I101985568, and re-confirmed 2026-08-12 by
inspecting ~2860 rows this script's own earlier run already attached). Batch
Create cannot carry PDF attachments; this script:

  1. Builds (or reads a cached) reference -> harvested-folder manifest
  2. Finds each Purchase Invoice's live Key via the REST API (by Reference)
  3. Converts receipt.pdf / receipt.* / myob_bill.pdf -> JPEG
  4. INSERT OR REPLACE into Images (Key, ContentType, Content, Timestamp)

Close Manager before running (SQLite write lock) -- the script refuses
--apply while it detects a running Manager Desktop process.

**2026-08-12 fix, take 2**: this script previously imported a `lib_myob`
module and required a `purchase_invoice_image_manifest.jsonl` built by
`build_purchase_invoices.py` -- neither exists anywhere in this repo's
history (both were part of the same lost pre-API-first builder pipeline as
`apply_manager_api.py`). The manifest is now built directly from the
harvested bill archive (`exports/myob/bills/by_bill/*/bill.json`) using the
same `{bill_number}-{issue_date:%Y%m%d}` Reference convention the rest of
the delta-migration pipeline uses.

Reference->Key lookup went through one more iteration: an initial rewrite
used the REST API (`lib_manager_api.ManagerAPI`) instead of the original's
regex-over-printable-strings SQLite parse, on the theory that an exact API
match beats a string heuristic. **That broke the actual use case**: Manager
Desktop bundles its own REST API server, so quitting the app (required for
the Images write) also kills the API -- confirmed live, `ConnectionRefused`
the moment `--apply` ran for real with Manager closed. The offline SQLite
read the original script used wasn't a shortcut, it was the only thing that
can work in this script's own required state (Manager closed). Restored
that requirement, but replaced the regex heuristic with an **exact**
protobuf field read: Purchase Invoice `Reference` is top-level field **2**
(length-delimited/UTF-8) on the `Objects.Content` blob, confirmed directly
against 5+ live records including a full-count cross-check (3161 Purchase
Invoice objects in SQLite == 3161 from the REST API) -- see
`manager_journal_format.fields()`, the existing stdlib protobuf reader this
uses instead of hand-rolling one. Everything else (the pdftoppm/sips JPEG
pipeline, skip-if-already-attached and ambiguous-Reference safety checks,
the Changes audit-table entry) is unchanged from the version that
successfully attached ~2860 images originally.

**2026-08-12: also attaches Debit Notes**, not just Purchase Invoices --
negative-total bills are Debit Notes (see myob-to-manager-migration's
delta-migration.md), and the same substantiating PDF is just as needed
there. Confirmed the same mechanism applies with no changes needed beyond
indexing a second ContentType: Debit Note `Reference` is also top-level
field 2 (ContentType `274fc6d0-2eac-43d0-8286-79c856e644aa`), and Images
rows are still keyed by the parent record's own Key regardless of which
document type it is.

Usage:
  python3 scripts/attach_purchase_images.py
  python3 scripts/attach_purchase_images.py --dry-run
  python3 scripts/attach_purchase_images.py --limit 20
  python3 scripts/attach_purchase_images.py --bill-only-fallback  # also use
      myob_bill.pdf for bills with no separately-harvested receipt.pdf
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import manager_journal_format as MJ  # noqa: E402

CT_PURCHASE_INVOICE = "58b9eb90-f6b8-4abc-8ea1-12fd77b8336e"
CT_DEBIT_NOTE = "274fc6d0-2eac-43d0-8286-79c856e644aa"
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".tif", ".tiff", ".bmp"}
ROOT = Path.cwd()
BILLS_DIR = ROOT / "exports" / "myob" / "bills" / "by_bill"


def net_ticks_now() -> int:
    return int(time.time() * 10_000_000) + 621355968000000000


def build_manifest(*, bill_only_fallback: bool) -> list[dict]:
    """reference -> harvested folder, direct from the bill archive -- see
    module docstring for why this replaced a file-based manifest input."""
    rows = []
    for folder in BILLS_DIR.iterdir():
        bf = folder / "bill.json"
        if not bf.exists():
            continue
        bill = json.loads(bf.read_text())["bill"]
        ref = f"{bill['number']}-{bill['issue_date'][:10].replace('-', '')}"
        if not bill_only_fallback and not (folder / "receipt.pdf").exists() \
                and not list(folder.glob("receipt.*")):
            continue  # no real receipt harvested, and fallback not requested
        rows.append({"reference": ref, "folder": str(folder)})
    return rows


def index_purchase_invoices(con: sqlite3.Connection) -> dict[str, list[str]]:
    """Reference -> [Keys] (rare recycled refs may have multiple), read
    directly from the SQLite Objects table -- must work fully offline,
    since Manager Desktop being closed (required for the later Images
    write) also takes its bundled REST API server down with it. Reference
    is protobuf top-level field 2 (length-delimited/UTF-8) on both a
    Purchase Invoice's and a Debit Note's Content (confirmed identical
    field number for both document types) -- see module docstring. Takes
    an already-open connection -- see image_already_attached's docstring
    for why a second connection to the same file is worth avoiding.
    Covers both content types under one dict since Images rows are keyed
    by the parent record's own Key regardless of which document type it
    is -- the caller doesn't need to know or care which one a given
    Reference resolved to."""
    by_ref: dict[str, list[str]] = {}
    for ct in (CT_PURCHASE_INVOICE, CT_DEBIT_NOTE):
        for key, content in con.execute(
            "SELECT Key, Content FROM Objects WHERE ContentType = ?", (ct,)
        ):
            ref = None
            for field_no, wire, value in MJ.fields(content):
                if field_no == 2 and wire == 2:
                    ref = value.decode("utf-8", errors="replace")
                    break
            if ref:
                by_ref.setdefault(ref, []).append(key)
    return by_ref


def image_already_attached(con: sqlite3.Connection, invoice_key: str) -> bool:
    """Takes an already-open connection -- a second, separate connection to
    the same file (the original design) was found to compound SQLite lock
    contention from an external reader (a Google Drive sync agent holding
    the .manager file open, confirmed via `lsof`) into a hard failure.
    Reusing the one connection already open for the run avoids adding a
    second lock request of our own into that contention."""
    row = con.execute("SELECT length(Content) FROM Images WHERE Key = ?", (invoice_key,)).fetchone()
    return bool(row and row[0] and row[0] > 10_000)


def find_source_file(folder: Path) -> Path | None:
    """Prefer linked receipt, then MYOB PDF, then any image."""
    for name in ("receipt.pdf", "receipt.jpg", "receipt.jpeg", "receipt.png"):
        p = folder / name
        if p.is_file() and p.stat().st_size > 0:
            return p
    for p in sorted(folder.glob("receipt.*")):
        if p.is_file() and p.stat().st_size > 0:
            return p
    for name in ("myob_bill.pdf", "myob_bill.jpg", "myob_bill.png"):
        p = folder / name
        if p.is_file() and p.stat().st_size > 0:
            return p
    for p in sorted(folder.iterdir()):
        if p.suffix.lower() in IMAGE_EXTS and p.is_file():
            return p
    return None


def to_jpeg(src: Path, dest: Path, max_edge: int = 2000) -> None:
    """Convert PDF/image → JPEG. Uses pdftoppm + sips/magick as available."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    suffix = src.suffix.lower()

    if suffix == ".pdf":
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            prefix = td_path / "page"
            # First page only — enough for receipt viewing; keeps DB size sane.
            subprocess.run(
                [
                    "pdftoppm",
                    "-jpeg",
                    "-r",
                    "150",
                    "-f",
                    "1",
                    "-l",
                    "1",
                    "-singlefile",
                    str(src),
                    str(prefix),
                ],
                check=True,
                capture_output=True,
            )
            # pdftoppm -singlefile writes prefix.jpg
            produced = Path(str(prefix) + ".jpg")
            if not produced.is_file():
                candidates = list(td_path.glob("*.jpg"))
                if not candidates:
                    raise RuntimeError(f"pdftoppm produced no jpeg for {src}")
                produced = candidates[0]
            _resize_jpeg(produced, dest, max_edge)
        return

    if suffix in IMAGE_EXTS:
        _resize_jpeg(src, dest, max_edge)
        return

    raise RuntimeError(f"unsupported receipt type: {src}")


def _resize_jpeg(src: Path, dest: Path, max_edge: int) -> None:
    """Resize/recompress via sips (macOS) or magick."""
    if src.suffix.lower() in {".jpg", ".jpeg"} and src.resolve() != dest.resolve():
        # Try sips first for resize
        if shutil.which("sips"):
            shutil.copy2(src, dest)
            subprocess.run(
                [
                    "sips",
                    "-s",
                    "format",
                    "jpeg",
                    "--resampleHeightWidthMax",
                    str(max_edge),
                    str(dest),
                ],
                check=True,
                capture_output=True,
            )
            return
    if shutil.which("magick"):
        subprocess.run(
            [
                "magick",
                str(src),
                "-resize",
                f"{max_edge}x{max_edge}>",
                "-quality",
                "85",
                str(dest),
            ],
            check=True,
            capture_output=True,
        )
        return
    if shutil.which("sips"):
        subprocess.run(
            ["sips", "-s", "format", "jpeg", str(src), "--out", str(dest)],
            check=True,
            capture_output=True,
        )
        subprocess.run(
            ["sips", "--resampleHeightWidthMax", str(max_edge), str(dest)],
            check=True,
            capture_output=True,
        )
        return
    # Pillow fallback
    from PIL import Image

    im = Image.open(src)
    if im.mode not in ("RGB", "L"):
        im = im.convert("RGB")
    im.thumbnail((max_edge, max_edge))
    im.save(dest, "JPEG", quality=85)


def attach_one(
    con: sqlite3.Connection,
    *,
    invoice_key: str,
    jpeg_bytes: bytes,
    commit_id: str,
    dry_run: bool,
) -> None:
    ts = net_ticks_now()
    if dry_run:
        return
    existing = con.execute(
        "SELECT length(Content) FROM Images WHERE Key = ?", (invoice_key,)
    ).fetchone()
    before = None
    if existing:
        before = con.execute(
            "SELECT ContentType, Content FROM Images WHERE Key = ?", (invoice_key,)
        ).fetchone()
    con.execute(
        "INSERT OR REPLACE INTO Images (Key, ContentType, Content, Timestamp) "
        "VALUES (?, ?, ?, ?)",
        (invoice_key, "image/jpeg", jpeg_bytes, ts),
    )
    # Audit: Object column points at the invoice; image content tracked loosely.
    con.execute(
        'INSERT INTO Changes (Key, "Commit", Object, User, Timestamp, '
        "ContentTypeBefore, ContentTypeAfter, ContentBefore, ContentAfter) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            str(uuid.uuid4()),
            commit_id,
            invoice_key,
            "attach_purchase_images",
            ts,
            "00000000-0000-0000-0000-000000000000",
            "00000000-0000-0000-0000-000000000000",
            before[1] if before else None,
            jpeg_bytes[:0],  # don't bloat Changes with full JPEG; image is in Images
        ),
    )


def _manager_running() -> bool:
    out = subprocess.run(
        ["pgrep", "-f", "Manager.app/Contents/MacOS/Manager"],
        capture_output=True, text=True,
    )
    return bool(out.stdout.strip())


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--manager-db", default=None, help="Business name, if more than one .manager file exists")
    ap.add_argument("--bill-only-fallback", action="store_true",
                     help="also attach myob_bill.pdf for bills with no separately-harvested receipt.pdf")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--cache-dir", default=None, help="Cache converted JPEGs here")
    args = ap.parse_args()

    if not args.dry_run and _manager_running():
        print("[ABORT] Manager Desktop appears to be running (pgrep matched). "
              "Quit it fully first -- this script writes directly to the .manager "
              "SQLite file, which Manager holds a lock on.")
        return 1

    db = MJ.resolve_manager_db(args.manager_db)
    cache = Path(args.cache_dir or (ROOT / "out" / "manager" / "receipt_jpegs"))
    cache.mkdir(parents=True, exist_ok=True)

    # Backup before write
    if not args.dry_run:
        bak = Path(str(db) + ".bak-" + time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()))
        shutil.copy2(db, bak)
        print(f"[ok] backup -> {bak}")

    rows = build_manifest(bill_only_fallback=args.bill_only_fallback)
    print(f"[info] candidate bills with a harvested source file: {len(rows)}")

    # One connection for the whole run (read-only for --dry-run, writable
    # otherwise) -- see image_already_attached's docstring for why a
    # second connection to the same file is worth avoiding.
    con = (
        sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        if args.dry_run
        else sqlite3.connect(str(db))
    )
    by_ref = index_purchase_invoices(con)
    print(f"[info] purchase invoices + debit notes in Manager: {sum(len(v) for v in by_ref.values())}")

    commit_id = str(uuid.uuid4())
    ok = skip = miss_inv = miss_file = fail = 0

    for i, row in enumerate(rows):
        if args.limit and i >= args.limit:
            break
        ref = row.get("reference") or ""
        folder = Path(row.get("folder") or "")
        keys = by_ref.get(ref) or []
        if not keys:
            miss_inv += 1
            continue
        if len(keys) > 1:
            # Ambiguous — skip rather than attach to wrong invoice
            print(f"[warn] ambiguous Reference {ref!r} -> {keys}; skipping")
            skip += 1
            continue
        invoice_key = keys[0]

        # Already has a non-trivial image?
        if image_already_attached(con, invoice_key):
            skip += 1
            continue

        src = find_source_file(folder) if folder.is_dir() else None
        if not src:
            miss_file += 1
            continue

        jpeg_path = cache / f"{ref.replace('/', '_')}.jpg"
        try:
            if not jpeg_path.is_file() or jpeg_path.stat().st_mtime < src.stat().st_mtime:
                to_jpeg(src, jpeg_path)
            jpeg_bytes = jpeg_path.read_bytes()
            if args.dry_run:
                print(f"[dry] {ref} ← {src.name} ({len(jpeg_bytes)} bytes) → {invoice_key}")
            else:
                attach_one(
                    con,
                    invoice_key=invoice_key,
                    jpeg_bytes=jpeg_bytes,
                    commit_id=commit_id,
                    dry_run=False,
                )
            ok += 1
        except Exception as e:
            fail += 1
            print(f"[fail] {ref}: {e}")

        if ok and ok % 100 == 0 and not args.dry_run:
            con.commit()
            print(f"[info] attached {ok}…")

    if con is not None:
        con.commit()
        con.close()

    print(
        f"\n[done] attached={ok} skipped={skip} "
        f"no_invoice={miss_inv} no_file={miss_file} fail={fail}"
    )
    if miss_inv and not args.dry_run:
        print(
            "[note] no_invoice means Batch Create hasn't imported those References yet "
            "(or Reference text differs)."
        )
    return 0 if fail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
