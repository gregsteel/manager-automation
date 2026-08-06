# Matching a custom invoice/report appearance — custom HTML themes

Manager's "Custom theme" feature lets you fully replace a document's or
report's printed/viewed HTML with your own — the right tool when a
stakeholder wants layout/letterhead/totals-emphasis matched to a specific
look. **Whether it currently works depends heavily on the exact Manager
Desktop build**, so verify against your own version before either
promising this will work or giving up on it:

- **On an older build** (confirmed broken on `26.4.27.3471`), the theme's
  own JS fetched from `/api4/transaction-view-v1`, and Manager's own
  embedding never passed a usable `business`/document-key into the theme's
  `window.location.search` — confirmed via direct testing that this failed
  identically for **View** (400 `"Business name is required"`) and
  **PDF/Print** (HTTP 500, `.NET` stack trace baked into the exported PDF),
  even using Manager's own unmodified default theme. This was a genuine
  server-side defect, not fixable from theme content.
- **On a later build** (confirmed working after a Manager Desktop update),
  this is fixed: the endpoint was renamed/unified to `/api4/view-v1`, its
  OpenAPI doc now explicitly documents that business context is
  auto-injected for themes running inside Manager's iframe, and both View
  and PDF export render real live data correctly with no query parameters
  supplied at all.

**Don't assume either state — check Help/About for your build, and if in
doubt, test with Manager's own stock default theme first** (create a New
Theme, don't edit it, try View) before concluding a custom theme is broken.
If it fails identically to the older-build symptoms above even with the
stock default, that confirms a server bug worth reporting rather than
continued client-side iteration; if it renders real data, proceed to build
a real theme.

## Current `/api4/view-v1` contract (confirmed on a working build)

One unified endpoint now serves **both** document themes (invoices, etc.)
and report themes (Balance Sheet, P&L) — there is no longer a separate
`transaction-view-v1` / `report-view-v1` split. Theme JS:

```js
const response = await fetch('/api4/view-v1' + window.location.search, {
  headers: { 'Accept': 'application/json' },
  credentials: 'same-origin',
});
const model = await response.json();
```

Response shape (the parts that matter for rendering — see a live theme's
embedded OpenAPI comment block for the full schema):

- `title`, `subtitles[]`, `reference`, `direction`, `language`
- `business: { name, logo, address, fields[] }` — `fields` holds labeled
  business-level values (e.g. a registration number) *if Manager populates
  them* (see caveat below); `businessName` (top-level) is a fallback used
  only when `business` is null.
- `recipient: { code, name, address, email }` — null for non-document views
  like reports.
- `status: { text, tone }` — `tone` is `positive`/`negative`/`neutral`
  (e.g. `{text:"Overdue", tone:"negative"}`); this replaced an earlier,
  undocumented `emphasis:{text,positive,negative}` shape — don't rely on
  the old field names if adapting a theme written against them.
- `fields[]` — **all** labeled document fields (Invoice date, Due date,
  custom fields, etc.) now arrive in one array; `displayAtTheTop` decides
  whether a field belongs in the header meta-row or further down the
  document. There is no longer a separate `custom_fields` array — a theme
  written against that shape needs to filter `fields` by `displayAtTheTop`
  itself instead of expecting Manager to pre-split them.
- `table: { description, columns[], rows[] }` — `columns[]` items have
  `label, key, align, nowrap, emphasis, shrinkToFit, subcolumns`; `rows[]`
  items have `cells[]` (1:1 with leaf columns), optional nested `rows[]`
  (group headers, for hierarchical reports), and `isTotalRow`. Cells have
  `text` plus optional `image`/`link` — there is no `value` field on a
  cell.
- `totals[]` — **top-level on the response, not nested inside `table`** —
  each entry has `label, text, number, emphasis`; render whichever row(s)
  have `emphasis: true` rather than assuming it's the last row (an
  informational line like "Includes GST 10%" can follow the real total).
- `footers[]` — pre-rendered HTML blocks (e.g. a "How to pay" section),
  sourced from Settings → Footers; can be empty even when a Footer is
  configured for the wrong document type — check per-document-type Footer
  scoping if this arrives empty unexpectedly.

**Use the supported presentation controls when a custom theme isn't
warranted (or isn't available on your build):**
- **Sales Invoice form-level display fields** — e.g. `HasLineDescription`
  (show/hide the Description column) is a plain field on the Sales
  Invoice form itself, settable in bulk via the ordinary API GET-merge-PUT
  pattern without touching any amount. Check each document type's own form
  fields for similar toggles (they vary per business/Manager version —
  there is no single central "Form Defaults" screen covering every
  document type in all versions, despite that being a reasonable-sounding
  guess).
- **Settings → Custom Fields** (scoped to Sales Invoices) — for
  document-specific content like payment/bank details.
- **Settings → Footers** — a standardized HTML block appended to every
  printed invoice (e.g. a "How to pay" section), scoped per document type.
  Footers are not static-only — confirmed (Manager forum, since v24.4.1)
  that a Footer's own Edit screen has a merge-tag picker (invoice number,
  balance due, etc.), and those tags resolve to real per-document values
  **before** the HTML reaches a custom theme's `m.footers` array (i.e.
  this works correctly even alongside a custom `/api4/view-v1` theme, not
  just Manager's default rendering) — a theme just needs to render
  whatever `m.footers` contains, no special handling required. Note the
  important distinction: merge tags only resolve when entered via the
  Footer module's own picker — pasting the same-looking tag syntax
  directly into theme HTML will not resolve and will print as literal
  text.

If your build is confirmed broken and pixel-parity is a hard requirement
now (can't wait for an update), the only known workaround is **downgrading
to an old Manager release** (v23 or earlier) — this is also what Manager's
own community/support points to when asked, since a working legacy theme
has to come from actually running an old Desktop version, not just copying
old-looking HTML into a new version's editor. This trades away every
newer-version fix and feature, so treat it as a last resort — updating
Manager Desktop instead is worth trying first, since the underlying bug is
confirmed fixed in at least one later build.

## Business-level fields (e.g. a business tax-registration number) not appearing in `business.fields` — check Country localization first

If an expected field doesn't even show up as an *input* on Settings →
Business Details (not just missing from the printed document), the likely
cause isn't a bug — it's that the business has no **Country** localization
applied. Country selection unlocks a whole extra section of
country-specific fields, tax codes, custom fields, report transformations,
and extensions for that jurisdiction — the field usually lives inside its
own country's section, not as a standalone universal field — but **where
you set it is version-dependent**: older Manager docs describe a Country
dropdown directly on the Business Details form, but on a confirmed current
build there is no such dropdown there at all — it's applied via
**Settings → Extensions** instead. Check both places rather than assuming
one; if you have more than one business in the same Manager account,
compare their Business Details forms directly — one already having the
country-specific section (fields, and a different form layout) while
another doesn't is the clearest confirmation of the gap.

A country's localization extension may also surface its own **tax-code
checklist** — a table of standard local tax codes, each flagged
Configured / Not present / a "not fully wired up" status distinct from
either — worth treating that third status as a real, worthwhile fix even
for a code that already exists with the right rate: it can mean the
code's reporting-category link isn't wired up, so its transactions have
correct *amounts* but are miscategorized (or absent) from tax reporting.
See [tax-au.md § The Australia tax-code checklist](tax-au.md#the-australia-tax-code-checklist)
for the concrete Australian version of this (which codes, the exact API
behavior, what's safe to blanket-apply vs. not) and
[tax-au.md § Checking whether GST was on a historical BAS](tax-au.md#checking-whether-gst-was-on-a-historical-already-lodged-bas)
for a related technique: verifying whether a specific transaction's tax
was already included in a historical compliance lodgement, using the
source system's own bracketing-Bill pattern rather than an external
government portal.

Separately, the API's `/business-form` endpoint (singular, no key) returns
a genuine **401 Unauthorized** for X-API-KEY auth (not 404) — Business
Details appears to be an owner/session-scoped setting deliberately walled
off from Access Tokens, so none of this can be inspected or fixed via the
API; it's UI-only. Once a country-specific field like ABN is actually
populated, the theme side already renders whatever `business.fields`
contains (see the `/api4/view-v1` contract above) — no template change
needed on that end.

**Confirmed the hard way, twice, on the same business: Country
localization's own Business Details fields (e.g. ABN) do NOT flow into
`business.fields` on `/api4/view-v1` at all** — not before applying the
Country extension, and not after. Treat this as a structural fact for this
Manager build, not a one-off glitch: whatever mechanism populates that
country-specific section of Business Details is entirely separate from
(and invisible to) the `view-v1` model. Don't spend time re-testing this
path for a field a theme needs to consume — go straight to the working
alternative below.

One genuinely useful, previously-undocumented endpoint found while
chasing this: **`GET /api4/extension-batch?business=<name>`** (X-API-KEY
auth, works directly — no `/api2` double-prefix trap since it's under
`/api4`) lists every registered Extension for a business — `name`,
`placement` (the relative page path it injects into), and `endpoint`
(its source URL). Useful for discovering a bundled report/tool
extension's own URL (e.g. a country pack's Business Activity Statement or
Taxable Payments Annual Report extension) without hunting through
Settings → Extensions by hand. **It does not help with ABN specifically**
— the tax-code checklist, supplier-ABN screen, and Business Details ABN
section from the Australia pack do not appear in this list at all,
confirming (not contradicting) the fact above: those screens are built
natively into Manager's own UI rather than delivered through the generic
Extension/iframe system, with no known API surface — same walled-off
pattern as the 401s on `/business-form`, `/extensions`, and
`/custom-fields`.

**The confirmed-working, version-independent alternative for any
business-level field a theme needs (not just ABN): Business-scoped Custom
Fields.** Settings → Custom Fields lets you define your own text fields
scoped to the business itself (found under a "Text Custom Fields" style
listing in the Custom Fields section — exact wording/navigation may vary
by version). Two separate steps are both required before a theme will see
anything, and skipping either silently leaves `business.fields` empty
with no error to explain why:
1. Enter an actual *value* for the field against the business record
   (on this build: Settings → Business Details itself grows a "Custom
   Fields" section once fields are scoped there — defining the field
   alone does not populate anything).
2. On the field's own Edit screen (Settings → Custom Fields → Edit),
   tick **"Show custom field on printed documents"** — unchecked by
   default, and entering a value in step 1 does not imply this is on.
   This single checkbox was the actual root cause the two times this
   looked like a broken API/theme.

Once both are done, the field appears in `business.fields` reliably, with
a real (business-generated) GUID `key` — confirmed non-null on this build,
contrary to the schema's general "key: null for ad-hoc fields" note — but
still not a value worth hardcoding, so a theme should match these by
`label` rather than `key` regardless, since the GUID isn't predictable
across installs. This gives a fully live-editable route to any
business-wide detail a theme needs (bank details, phone, registration
numbers, anything) without touching theme code, and — per the confirmed
fact above — it's not just "more portable" than a Country extension's
bundled fields, it's the only one of the two that actually reaches a
theme at all.

**Custom Fields on other record types (Customer, Supplier, etc.) use a
different, older, flatter storage shape than the Business-scoped one
above — confirmed via a live bulk import of a supplier-level registration
number.** A Supplier's own form carries a plain `CustomFields` object keyed
by the field definition's own GUID, one flat level, e.g.
`"CustomFields": {"9483841a-...": "46 156 477 851"}` — this is the
"classic" custom fields format, distinct from the newer `CustomFields2`
shape (`{Strings:{}, Decimals:{}, Dates:{}, ...}` typed buckets) seen on
other forms (e.g. Sales Invoice). **Don't assume one shape from having
seen the other** — check the specific record type's own form for an
existing populated value before writing a bulk-update script against it.
See [tax-au.md § ABN](tax-au.md#abn-australian-business-number) for the
full worked bulk-import recipe (discover the field's GUID from one
manually-entered record, then GET-merge-PUT the rest) — the technique
generalizes to any per-record custom field on any record type, not just a
country-specific registration number.

**Building a dynamic "how to pay"-style block without Manager's Footer
merge-tag system:** a document theme already receives the document's own
reference number directly (`reference` at the top level of the
`/api4/view-v1` response — e.g. the invoice number) alongside whatever
business-level custom fields are populated as above. This means a theme
can construct something like a bank-deposit payment block **entirely
client-side**, combining `business.fields` (bank name/account/BSB, kept
live-editable in Manager without redeploying the theme) with the
document's own `reference` — with no need to touch Settings → Footers or
learn Manager's separate, version-gated merge-tag syntax for that section
at all. Reserve Settings → Footers (see above) for cases where the theme
genuinely can't reach the data it needs (e.g. content that varies by
recipient in a way the view model doesn't expose).

## Report themes (Balance Sheet, P&L, etc.)

Report themes go through the **same `Settings → Themes` editor** as
document themes — paste raw theme HTML into a New Theme there, no separate
installer required. Manager's developer confirmed on the forum that a
"Custom Theme" checkbox was added directly to the Balance Sheet and P&L
report screens (with more report types planned) — that per-report checkbox,
not a global Settings page, is where an installed theme actually gets
selected. **This checkbox is version-gated** — it postdates a build where
it did not yet exist on the report's own edit form; if you don't see it,
your Manager Desktop version likely predates that rollout (check
Help/About and compare against the release date of the forum
announcement).

Manager also publishes an official, ready-made theme repo for reports
([github.com/Manager-io/themes](https://github.com/Manager-io/themes),
GitHub Pages at `manager-io.github.io/themes`) with a bundled Extension UI
for bulk-installing its designs — **that Extension is only a convenience
wrapper, not a requirement**: its install path goes through
`window.parent.postMessage(...)` calling `PUT /api4/report-theme` (per its
own README), which needs a genuine Manager Extension (`Settings →
Extensions`, with a `Placement` field — the relative page path the iframe
injects into, e.g. `/bank-and-cash-accounts` — that must be set correctly
or the extension silently shows nothing). Simpler to skip the Extension
entirely and just paste one of the repo's theme HTML files directly into
`Settings → Themes → New Theme`, then apply it via the report's own
"Custom Theme" checkbox. Confirmed separately: `GET/PUT
/api4/report-theme*` are not reachable via plain X-API-KEY REST calls
(`lib_manager_api.py` / `curl`) — genuine router-level 404s — so don't try
to script installation via that path either way; it's Extension-postMessage
or UI-paste only.

If you hit `HTTP 404 ... /api4/...` from `lib_manager_api.py` unexpectedly,
check `self.base` first — `MANAGER_API_URL` in `.env` is documented as
including an `/api2` suffix, so appending an `/api4/...` path naively
produces an invalid double-prefixed URL (`.../api2/api4/...`) that 404s for
a completely different, uninteresting reason. Strip any trailing `/api\d+`
segment to get the bare `http://127.0.0.1:<port>` host before constructing
`/api4/...` paths.
