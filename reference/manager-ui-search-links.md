# Linking into Manager's own UI from a generated dashboard

How to make a row in a locally-generated HTML report clickable straight
into the matching filtered list in Manager Desktop's own web UI — found
2026-08-06 while building the director-advance dashboard's "make it a
link" request, general enough to reuse for any future dashboard.

Reference implementation: `manager_search_url()` /
`manager_web_root()` / `manager_business_name()` in a host project's
`scripts/build_reconciliation_dashboard.py` (a project-instance dashboard,
not part of this skill — see that project's own
`docs/DIRECTOR_ADVANCE_RECONCILIATION.md`) — copy these three functions
into a new script rather than re-deriving them.

## There is no per-record "View" link — don't try to build one

The obvious ask is "link straight to this Journal Entry/Purchase Invoice".
Don't attempt it:

- **The REST API never exposes one.** Every list/detail response has
  `edit`/`view` fields in its schema, and they are always `null` over the
  API (`manager journal list --raw` — confirmed 2026-08-06). This isn't a
  missing permission, it's just not populated for API-key auth.
- **The web UI's own "View" link is an opaque, undocumented, protobuf-style
  encoded blob** (`/journal-entry-view?<base64url-blob>`), not a
  `?key=<uuid>` query param. Decoding one confirmed the record's own key
  *is* embedded in there — as a **.NET-style mixed-endian GUID byte
  layout** (first 4 bytes reversed, next 2 reversed, next 2 reversed, last
  8 bytes as-is — the classic `System.Guid.ToByteArray()` quirk) — but
  the rest of the blob also carries breadcrumb/list-context state with an
  unverified schema. **Reconstructing a message well enough that a wrong
  field doesn't silently point at a *different* transaction isn't a risk
  worth taking on real financial records** — a bad link that 404s is
  obviously wrong; a bad link that opens the wrong Journal Entry looking
  exactly as confident as a right one is not.

## What *is* safe: a filtered list-search link

Manager's list-search ("Term" box on any list page — Journal Entries,
Purchase Invoices, Payments, etc.) turns out to use a **much simpler,
byte-identical envelope regardless of list type or business content** —
only the search term (and the business name) vary. Confirmed 2026-08-06 by
diffing the URL produced by an identical search across five different list
types (`journal-entries`, `purchase-invoices`, `payments`, `receipts`,
`inter-account-transfers`): the query-string blob was **byte-for-byte
identical** for the same search term; only the URL path segment differed.

Structure (protobuf-ish, base64url-encoded, no `=` padding):

```
[tag a2 06][varint len][business name UTF-8 bytes]
[fixed 15 bytes: b80c00c00c00b80d00c00d00e80d00]
[tag b2 0e][varint len][search term UTF-8 bytes]
[fixed 29 bytes: d00f00a81000b81000c81000f01000c01100c81100901200f0fb0100]
```

```python
def _pvarint(n: int) -> bytes:
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        out.append(b | 0x80 if n else b)
        if not n:
            return bytes(out)

def manager_search_url(web_root, business_name, list_path, term):
    if not term or not business_name or not web_root:
        return None
    name_b, term_b = business_name.encode(), term.encode()
    blob = (b"\xa2\x06" + _pvarint(len(name_b)) + name_b
            + bytes.fromhex("b80c00c00c00b80d00c00d00e80d00")
            + b"\xb2\x0e" + _pvarint(len(term_b)) + term_b
            + bytes.fromhex("d00f00a81000b81000c81000f01000c01100c81100901200f0fb0100"))
    token = base64.urlsafe_b64encode(blob).rstrip(b"=").decode()
    return f"{web_root}/{list_path}?{token}"
```

Verified **cold** — a brand-new headless browser context, zero cookies,
navigating directly to a constructed URL with no prior visit to
`/businesses` — lands correctly on the filtered list. It is not
session-bound; the business identity is baked into the blob itself (its
name, in plaintext, length-prefixed) rather than resolved from a cookie.

## Getting the two inputs the URL needs

- **`web_root`**: Manager Desktop's local API and web UI share the same
  port. Strip `/api2` off `ManagerAPI.base` — don't re-detect the port
  independently (e.g. re-running the `lsof` trick from SKILL.md) or you
  risk it disagreeing with whatever port the rest of the script's API
  calls are actually using.
- **`business_name`**: not exposed by any dedicated "whoami" endpoint —
  read it off the `business.name` key that every ordinary list response
  already carries (`api.get("/purchase-invoices", pageSize=1)["business"]["name"]`),
  rather than hardcoding the string (this keeps the generator reusable for
  a different business without editing the script).

Both lookups should fail soft (return `None`), and `manager_search_url`
already returns `None` for any missing input — the caller doesn't need
its own guard, and every row in the dashboard just renders as plain text
instead of a link when Manager isn't reachable at build time.

## Picking which list to search

A reconciliation dashboard mixes records that live in different Manager
list types depending on the *source* system's own transaction type. Map
it explicitly rather than guessing a generic list:

```python
MANAGER_LIST_PATH_BY_TXN_TYPE = {
    "General journal": "journal-entries",
    "Bill payment": "journal-entries",
    "Payment": "payments",
    "Spend money": "payments",
    "Receipt": "receipts",
    "Receive money": "receipts",
    "Transfer money": "inter-account-transfers",
}
```

Default to `"journal-entries"` for anything unmapped — it's the most
common type in a MYOB-sourced `journal_dictionary.tsv` and a search there
simply returns nothing (visibly, harmlessly) if the record actually lives
elsewhere, rather than erroring.

## Search term choice

Use whatever reference is **unique enough to land on (or very near) the
single right record** — a Purchase Invoice's own `reference` field (e.g.
`00000865-20151219`) or the source system's own reference number
(`ref_no`, e.g. `SP000491`), not free-text descriptions — Manager's Term
search matches substrings anywhere, so a generic description like
"Transfer money" would return the whole list, not a useful filter.

## Durability caveats — say these out loud to the user, don't bury them

- **The port changes every Manager Desktop launch.** A link is only good
  for as long as the same Manager process (same port) that was running
  when the dashboard was generated stays up. This is fine for the common
  case (dashboard regenerated and opened while Manager is open
  side-by-side) but means links go stale on restart — regenerate the
  dashboard rather than trying to fix stale links in place.
- **This is an undocumented internal format**, not a contract Manager's
  vendor guarantees. It could change on any release. If links stop
  working, re-derive the byte template the same way (diff two live search
  URLs for different terms on the current version) rather than assuming
  the old bytes are still right.
