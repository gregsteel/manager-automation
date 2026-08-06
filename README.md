# manager-automation

## What is Manager.io?

[Manager.io](https://www.manager.io/) is free, self-hosted accounting software for Windows, macOS, and Linux (also available as [Cloud Edition](https://www.manager.io/cloud-edition)). It covers sales, purchases, banking, payroll, and the full ledger, with an HTTP API (`/api2`) for automation.

## What this skill does

This project provides a [Claude Code](https://claude.com/claude-code) / 
Cursor **agent skill**: durable, reusable knowledge about **Manager.io 
itself** — its REST API's real behavior, quirks, and safe-operation practices — 
independent of any particular source system being migrated from or company 
using it.

This is not a standalone program you run; it's a knowledge package an
agent reads. Start at [`SKILL.md`](SKILL.md) — it's the entry point and
links to everything else here.

## Using it in a project

Symlink this repo into a host project's skill directories rather than
copying it in:

```
project/.claude/skills/manager-automation -> /path/to/manager-automation
project/.cursor/skills/manager-automation -> ../../.claude/skills/manager-automation
```

It expects a sibling (`manager-accounting` skill/CLI) from **[`mprokopov/manager-ai-skills`](https://github.com/mprokopov/manager-ai-skills)** symlinked in as

```
project/.claude/skills/manager-accounting -> /path/to/manager-ai-skills/skills/manager-accounting
project/.cursor/skills/manager-accounting -> ../../.claude/skills/manager-accounting
```

Scripts in [`scripts/`](scripts/) are the **single canonical copy** —
a host project that wants to run one should symlink it in
(`project/scripts/<name>.py -> ../.claude/skills/manager-automation/scripts/<name>.py`),
never hand-copy it. `lib_manager_api.py` resolves the project's `.env`
by searching upward from the current working directory, so scripts must
be invoked with the project root as the working directory.

## Structure

| Path | Contents |
|---|---|
| [`SKILL.md`](SKILL.md) | Golden rules, hard-won Manager facts, when to use which tool |
| [`reference/invoice-linking.md`](reference/invoice-linking.md) | Payment/Receipt/Journal application to invoices, AP cascade risk |
| [`reference/chart-of-accounts-and-banking.md`](reference/chart-of-accounts-and-banking.md) | COA creation, builtin AR/AP/RE, Bank-and-Cash accounts, Start/Lock Date |
| [`reference/tax-codes.md`](reference/tax-codes.md) | Tax code rate verification, one-GL-account-per-code design |
| [`reference/custom-themes.md`](reference/custom-themes.md) | Custom HTML document/report themes, the `/api4/view-v1` contract |
| [`reference/live-trial-balance-computation.md`](reference/live-trial-balance-computation.md) | Computing a TB from live API data, Retained-Earnings blind spot |
| [`reference/payroll.md`](reference/payroll.md) | Payroll/STP-style lodgement (Manager has no lodgement feature) |
| [`reference/manager-ui-search-links.md`](reference/manager-ui-search-links.md) | Linking a dashboard row into Manager's own filtered UI list |
| [`reference/reconciliation-matching.md`](reference/reconciliation-matching.md) | Matching two pools of dated dollar amounts with no shared key |
| [`reference/tax-au.md`](reference/tax-au.md) | Country-specific: Australian GST/ABN/BAS/PAYGW/FBT/Super/STP |
| [`scripts/`](scripts/) | API client (`lib_manager_api.py`), AP audits, backup, journal formatting, Playwright TB export |

## Related tools and skills

- **[`manager-mcp`](https://github.com/flumpiey/manager-mcp)** — scoped
  MCP server for routine, human-initiated, single-transaction bookkeeping
  (record a payment, issue an invoice). Preferred over hand-rolled API
  calls for that case; not a substitute for anything here touching its
  denylist (COA, tax codes) or bulk/scripted operations. Set up on demand
  per task, torn down after — see `SKILL.md` "Complementary tool".
- **[`mprokopov/manager-ai-skills`](https://github.com/mprokopov/manager-ai-skills)**
  (`manager-accounting` skill/CLI) — quick reads and spot-checks (aged
  receivables, GUID lookups). Not a dependency of this repo, but commonly
  used alongside it; don't confuse it with `manager-mcp`'s own
  same-named skill.
- **`myob-to-manager-migration`** (sibling repo) — depends on *this*
  skill for everything Manager-side. If you're migrating a company from
  MYOB, start there instead.

## Scope

Applies to **any** Manager.io business — routine bookkeeping automation,
one-off bulk fixes, dashboards, or a migration's Manager-side half. No
MYOB or migration-specific content lives here. Fork/extend it like any
skill: durable, reusable Manager knowledge belongs here; a specific
company's instance-only status belongs in that company's own project
`docs/`.

## License

[MIT](LICENSE)
