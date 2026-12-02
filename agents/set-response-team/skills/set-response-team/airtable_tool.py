#!/usr/bin/env python3
"""Airtable helper for the set-response-team agent. Standard library only.

Commands:
  list-unassigned                 Print a JSON list of requests whose Responsible Team is empty.
  set RECORD_ID TEAM "REASON"     Set Responsible Team (and Team Reason) on one record.

The token is read from the AIRTABLE_TOKEN environment variable. In Claude Managed Agents
it is a vault placeholder that is replaced with the real token only when the request
leaves the sandbox, so the script never sees the real value.

The script can only read requests and write the two team fields. It never changes any
other field and never overwrites a team that is already set.
"""
import json
import os
import re
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

API = "https://api.airtable.com/v0"
ROUTING = json.loads((Path(__file__).resolve().parent / "routing.json").read_text("utf-8"))
FIELDS = ROUTING["fields"]
TEAMS = tuple(ROUTING["teams"])
RECORD_ID_RE = re.compile(r"^rec[A-Za-z0-9]{14}$")
MAX_REASON = 300
MAX_DESCRIPTION = 2000


class AirtableError(Exception):
    """An Airtable call failed. Carries the HTTP status and Airtable's error type only."""

    def __init__(self, status, kind=""):
        super().__init__(f"Airtable error {status} {kind}".strip())
        self.status = status
        self.kind = kind


def _error_kind(err):
    try:
        body = json.loads(err.read().decode("utf-8"))
        kind = body.get("error")
        kind = kind.get("type") if isinstance(kind, dict) else kind
    except (ValueError, OSError, AttributeError):
        kind = ""
    return re.sub(r"[^A-Za-z0-9_ ]", "", str(kind or ""))[:60]


def ssl_context():
    """Verified TLS. Only Python's strict X.509 profile is relaxed (HTTPS-inspecting proxies
    often present a root without an Authority Key Identifier); chain and host name stay verified."""
    ctx = ssl.create_default_context()
    ctx.verify_flags &= ~ssl.VERIFY_X509_STRICT
    return ctx


class Airtable:
    def __init__(self, token, base_id=ROUTING["base_id"], table_id=ROUTING["table_id"], timeout=20):
        self._token = token
        self._url = f"{API}/{base_id}/{table_id}"
        self._timeout = timeout
        self._ssl = ssl_context()

    def _request(self, method, url, body=None):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(url, data=data, method=method, headers={
            "Authorization": f"Bearer {self._token}",
            "Content-Type": "application/json"})
        for attempt in range(3):
            try:
                with urllib.request.urlopen(req, timeout=self._timeout, context=self._ssl) as resp:
                    return json.loads(resp.read().decode("utf-8") or "{}")
            except urllib.error.HTTPError as err:
                if err.code == 429 and attempt < 2:  # 5 requests/second/base
                    time.sleep(1 + attempt)
                    continue
                raise AirtableError(err.code, _error_kind(err)) from None
            except (urllib.error.URLError, TimeoutError, OSError):
                raise AirtableError(0, "NETWORK") from None

    def list_unassigned(self):
        wanted = [FIELDS[k] for k in ("request_id", "category", "subcategory", "description", "status")]
        records, offset = [], None
        for _ in range(50):  # at most 5000 records
            params = [("filterByFormula", "{%s}=BLANK()" % FIELDS["team"]), ("pageSize", "100"),
                      ("sort[0][field]", FIELDS["request_id"]), ("sort[0][direction]", "asc")]
            params += [("fields[]", name) for name in wanted]
            if offset:
                params.append(("offset", offset))
            res = self._request("GET", f"{self._url}?{urllib.parse.urlencode(params)}")
            records += res.get("records", [])
            offset = res.get("offset")
            if not offset:
                break
        return records

    def get(self, record_id):
        return self._request("GET", f"{self._url}/{record_id}")

    def update(self, record_id, fields):
        return self._request("PATCH", f"{self._url}/{record_id}", {"fields": fields})


def _select_name(value):
    if isinstance(value, dict):
        return value.get("name")
    return value or None


def to_item(record):
    f = record.get("fields", {})
    category = _select_name(f.get(FIELDS["category"]))
    description = (f.get(FIELDS["description"]) or "").strip()
    return {
        "record_id": record["id"],
        "request_id": f.get(FIELDS["request_id"]),
        "category": category,
        "subcategory": _select_name(f.get(FIELDS["subcategory"])),
        "status": _select_name(f.get(FIELDS["status"])),
        "rule_team": ROUTING["category_team"].get(category),
        "description": description[:MAX_DESCRIPTION],
    }


def clean_reason(reason):
    text = " ".join("".join(ch if ch >= " " else " " for ch in str(reason)).split())
    return text[:MAX_REASON]


def cmd_list(client):
    return [to_item(r) for r in client.list_unassigned()]


def cmd_set(client, record_id, team, reason):
    if not RECORD_ID_RE.match(record_id or ""):
        raise ValueError("invalid record id")
    if team not in TEAMS:
        raise ValueError(f"team must be one of: {', '.join(TEAMS)}")
    current = _select_name(client.get(record_id).get("fields", {}).get(FIELDS["team"]))
    if current:
        return {"record_id": record_id, "status": "skipped", "team": current,
                "note": "team already set; not changed"}
    fields = {FIELDS["team"]: team}
    reason = clean_reason(reason)
    if reason and FIELDS.get("reason"):
        fields[FIELDS["reason"]] = reason
    client.update(record_id, fields)
    return {"record_id": record_id, "status": "updated", "team": team}


def main(argv, client=None):
    if not argv or argv[0] not in ("list-unassigned", "set"):
        print(__doc__.strip(), file=sys.stderr)
        return 2
    try:
        if client is None:
            token = os.environ.get("AIRTABLE_TOKEN", "")
            if not token:
                raise ValueError("AIRTABLE_TOKEN is not set")
            client = Airtable(token)
        if argv[0] == "list-unassigned":
            result = cmd_list(client)
        else:
            if len(argv) != 4:
                raise ValueError('usage: set RECORD_ID TEAM "REASON"')
            result = cmd_set(client, argv[1], argv[2], argv[3])
    except (ValueError, AirtableError) as exc:
        print(json.dumps({"error": str(exc)}))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
