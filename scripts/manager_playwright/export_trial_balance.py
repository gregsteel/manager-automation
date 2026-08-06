#!/usr/bin/env python3
"""Export a fresh Trial Balance PDF from Manager Desktop's own web UI via
Playwright, saving it to exports/manager/trial_balance_current.pdf (the
file `reconcile_manager_to_myob.py` reads for the authoritative sign-off
gate -- see Golden Rule 4, project only trusts the UI export, not a live
API/DB reconstruction).

Manager Desktop uses a random local port each launch -- find it with
`lsof -nP -iTCP -sTCP:LISTEN | rg -i ManagerSe` (see SKILL.md) and pass
it with --port.

Navigation notes (first built 2026-08-04, may need adjusting if Manager's
UI changes -- confirmed working on version 26.7.23.3657):
  - Business list -> click business name -> left nav "Reports" -> "Trial
    Balance" (under General Ledger) -> "New Report".
  - The From/To date inputs use a `mx-datepicker` popup that intercepts
    clicks on anything underneath it -- do NOT click another form field
    to dismiss it (flaky, the popup can still be mid-animation and
    swallow the click). Press Tab then Escape instead.
  - The "To" label's own `following::input[1]` resolves to the *From*
    input, not To -- both labels precede both inputs in DOM order (grid
    layout), so anchor on "From" and take `following::input[2]` to reach
    the To field.
  - Default From/To on a fresh form is today/today. Always pass --to-date
    pinned to MYOB's own trial balance snapshot date (e.g. 30/6/2026) --
    leaving To at today pulls in every Manager-only posting made after
    MYOB's snapshot (new BAS lodgements, today's GST entries, etc.) and
    they show up as false reconciliation mismatches that don't exist.
  - The PDF button triggers a real browser download; Playwright's
    `expect_download` captures it directly, no filesystem polling needed.

Usage:
  python3 scripts/manager_playwright/export_trial_balance.py \\
      --port 55667 --business "Your Business" --from-date 30/6/2015
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

# Path.cwd(), not Path(__file__) -- this file lives inside the skill, which
# gets symlinked into a host project's scripts/. Resolving from __file__
# follows the symlink back to the skill's own directory instead of the
# project root, silently writing the export into the skill repo instead of
# the project (found 2026-08-06: created a stray manager-automation/exports/
# directory). Always invoke with the project root as the working directory,
# same convention as lib_manager_api.py's .env resolution.
DEFAULT_OUT = Path.cwd() / "exports" / "manager" / "trial_balance_current.pdf"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", required=True, type=int, help="Manager Desktop's current local port")
    ap.add_argument("--business", required=True, help="Exact business name as shown in the Businesses list")
    ap.add_argument("--from-date", dest="from_date", required=True, help="D/M/YYYY, e.g. 30/6/2015 (business start)")
    ap.add_argument("--to-date", dest="to_date", default=None,
                     help="D/M/YYYY -- pin this to MYOB's own trial balance snapshot date "
                          "(e.g. 30/6/2026), NOT left at today. The form defaults To to today, "
                          "which pulls in Manager-only postings MYOB was never going to have and "
                          "shows up as false reconciliation mismatches.")
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    ap.add_argument("--headed", action="store_true", help="Show the browser window (debugging)")
    args = ap.parse_args()

    base = f"http://127.0.0.1:{args.port}"

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=not args.headed)
        context = browser.new_context(accept_downloads=True, viewport={"width": 1400, "height": 1000})
        page = context.new_page()

        page.goto(f"{base}/businesses", timeout=15000)
        page.wait_for_timeout(1000)
        page.click(f"text={args.business}")
        page.wait_for_timeout(2000)
        page.click("text=Reports")
        page.wait_for_timeout(1500)
        page.click("text=Trial Balance")
        page.wait_for_timeout(1500)
        page.click("text=New Report")
        page.wait_for_timeout(1500)

        from_field = page.get_by_text("From", exact=True).locator("xpath=following::input[1]")
        from_field.click()
        from_field.fill("")
        from_field.type(args.from_date)
        page.keyboard.press("Tab")
        page.wait_for_timeout(300)
        page.keyboard.press("Escape")
        page.wait_for_timeout(500)

        if args.to_date:
            # NOTE: "To" label's own following::input[1] resolves to the SAME
            # input as "From" -- this form's DOM lists both labels before both
            # inputs (grid layout), so "following" from either label hits the
            # first <input> in document order. Anchor on "From" and take the
            # second input instead.
            to_field = page.get_by_text("From", exact=True).locator("xpath=following::input[2]")
            to_field.click()
            to_field.fill("")
            to_field.type(args.to_date)
            page.keyboard.press("Tab")
            page.wait_for_timeout(300)
            page.keyboard.press("Escape")
            page.wait_for_timeout(500)

        # Must tick this -- reconcile_manager_to_myob.py's PDF parser keys
        # off the leading "1-2310"-style code on each line. Without it every
        # account name appears with no code and silently falls into the
        # "Manager-only" bucket instead of being compared at all.
        page.click("text=Show account codes")
        page.wait_for_timeout(300)

        page.click("text=Create")
        page.wait_for_timeout(3000)

        with page.expect_download(timeout=15000) as download_info:
            page.click("text=PDF")
        download = download_info.value
        download.save_as(args.out)
        print(f"[ok] saved {args.out}")

        browser.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
