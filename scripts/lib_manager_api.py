"""Manager.io API v2 client (stdlib only).

Loads MANAGER_API_URL / MANAGER_API_KEY from the workspace `.env` (or the
process environment). Used by apply scripts for form GET/POST/PUT/DELETE.

Do not shell out to the bash `manager` CLI for bulk writes (macOS /bin/bash
3.2 breaks on ${var^^}).

This is the **skill-local, portable copy** (canonical source for reuse in a
fresh migration project) -- kept in sync by hand with the working project
copy under the host project's own `scripts/`. Unlike that copy, `.env` is
located by searching upward from the current working directory rather than
from this file's own location, since this file's location is inside the
skill (which may be symlinked into any project), not the project itself.
Always invoke migration scripts with the project root as the working
directory (the established convention throughout this skill) so this
resolves correctly.
"""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any


def _find_env_path() -> Path:
    d = Path.cwd()
    for candidate in (d, *d.parents):
        p = candidate / ".env"
        if p.is_file():
            return p
    return Path.cwd() / ".env"


ENV_PATH = _find_env_path()

UUID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)

# entity alias -> form path segment
FORM_PATHS: dict[str, str] = {
    "receipt": "receipt-form",
    "payment": "payment-form",
    "journal": "journal-entry-form",
    "journal-entry": "journal-entry-form",
    "purchase-invoice": "purchase-invoice-form",
    "purchase": "purchase-invoice-form",
    "sales-invoice": "sales-invoice-form",
    "sales": "sales-invoice-form",
    "debit-note": "debit-note-form",
    "credit-note": "credit-note-form",
    "customer": "customer-form",
    "supplier": "supplier-form",
    "bank-account": "bank-or-cash-account-form",
    "account": "account-form",
    "starting-balance": "starting-balance-form",
}

LIST_PATHS: dict[str, str] = {
    "receipt": "receipts",
    "payment": "payments",
    "journal": "journal-entries",
    "journal-entry": "journal-entries",
    "purchase-invoice": "purchase-invoices",
    "purchase": "purchase-invoices",
    "sales-invoice": "sales-invoices",
    "sales": "sales-invoices",
    "debit-note": "debit-notes",
    "credit-note": "credit-notes",
    "customer": "customers",
    "supplier": "suppliers",
    "inter-account-transfer": "inter-account-transfers",
}


def load_dotenv(path: Path | None = None) -> None:
    """Load KEY=VALUE from .env into os.environ (does not override existing)."""
    p = path or ENV_PATH
    if not p.is_file():
        return
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


def require_env() -> tuple[str, str]:
    load_dotenv()
    base = os.environ.get("MANAGER_API_URL")
    key = os.environ.get("MANAGER_API_KEY")
    if not base or not key:
        raise RuntimeError(
            "Set MANAGER_API_URL and MANAGER_API_KEY (in .env or the environment)"
        )
    return base, key


class ManagerAPI:
    def __init__(self, base_url: str | None = None, api_key: str | None = None):
        if base_url and api_key:
            self.base = base_url.rstrip("/")
            self.api_key = api_key
        else:
            self.base, self.api_key = require_env()

    def _request(
        self,
        method: str,
        path: str,
        body: dict | list | None = None,
        query: dict | None = None,
    ) -> Any:
        path = path if path.startswith("/") else f"/{path}"
        url = self.base + path
        if query:
            url += "?" + urllib.parse.urlencode(
                {k: v for k, v in query.items() if v is not None}
            )
        data = None
        headers = {
            "X-API-KEY": self.api_key,
            "Accept": "application/json",
        }
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                raw = resp.read()
                if not raw:
                    return None
                return json.loads(raw.decode("utf-8"))
        except urllib.error.HTTPError as e:
            err_body = e.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"HTTP {e.code} {method} {path}: {err_body[:800]}") from e
        except urllib.error.URLError as e:
            raise RuntimeError(
                f"API unreachable ({self.base}): {e.reason}. "
                "Is Manager running? Refresh MANAGER_API_URL port if Desktop."
            ) from e

    def get(self, path: str, **query: Any) -> Any:
        return self._request("GET", path, query=query or None)

    def post(self, path: str, body: dict | list) -> Any:
        return self._request("POST", path, body=body)

    def put(self, path: str, body: dict | list) -> Any:
        return self._request("PUT", path, body=body)

    def delete(self, path: str) -> Any:
        return self._request("DELETE", path)

    def form_path(self, entity: str, key: str | None = None) -> str:
        seg = FORM_PATHS.get(entity)
        if not seg:
            raise ValueError(f"unknown entity {entity!r}; known: {sorted(FORM_PATHS)}")
        return f"/{seg}/{key}" if key else f"/{seg}"

    def get_form(self, entity: str, key: str) -> dict:
        out = self.get(self.form_path(entity, key))
        if not isinstance(out, dict):
            raise RuntimeError(f"expected form object for {entity}/{key}")
        return out

    def post_form(self, entity: str, body: dict) -> Any:
        return self.post(self.form_path(entity), body)

    def put_form(self, entity: str, key: str, body: dict) -> Any:
        return self.put(self.form_path(entity, key), body)

    def delete_form(self, entity: str, key: str) -> Any:
        return self.delete(self.form_path(entity, key))

    def list_all(self, entity: str, page_size: int = 500, **query: Any) -> list[dict]:
        path = f"/{LIST_PATHS[entity]}"
        first = self.get(path, pageSize=page_size, **query)
        key = [k for k in first if isinstance(first[k], list)][0]
        rows = list(first[key])
        skip = page_size
        total = first.get("totalRecords", len(rows))
        while skip < total:
            page = self.get(path, pageSize=page_size, skip=skip, **query)
            rows.extend(page[key])
            skip += page_size
        return rows
