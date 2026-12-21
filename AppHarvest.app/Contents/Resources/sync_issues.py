"""Group last-known report flags by the next action. No API calls or archive writes."""

import csv
import datetime as dt
import re
from pathlib import Path
from zoneinfo import ZoneInfo

# Apple details may contain private URLs, identifiers or request data. Only emit
# our own descriptions. The original status remains available in the local CSV.
_ACTIONS = {
    "access": (
        "Check reporting access",
        "Check the team key and its reporting permissions. Some reports require a different role.",
        "settings",
    ),
    "requests": (
        "Check analytics requests",
        "Check that requests exist for these apps. Read-only checks cannot create requests.",
        "settings",
    ),
    "partial": (
        "Incomplete analytics",
        "Some report segments are missing. Check analytics again to look for the remaining parts.",
        "analytics",
    ),
    "review": (
        "Review individual reports",
        "See the last exported status CSV for individual request details.",
        "status",
    ),
    "imports": (
        "Files skipped during export",
        "Check the import log for missing or damaged local files. Restore them before rebuilding exports.",
        "errors",
    ),
}
_CHECKS = {"quick": "Quick sync", "full": "Full sync", "analytics": "Check analytics"}
_MALFORMED = (
    "Empty file",
    "Damaged gzip",
    "Unexpected report format",
    "Segment size mismatch",
)
_TRANSIENT = re.compile(
    r"^(?:429\b|5\d\d\b|ConnectionError|ReadTimeout|ConnectTimeout|Timeout|ProtocolError"
    r"|ChunkedEncodingError|Network or rate limit|Sync interrupted|Repeated Apple server errors"
    r"|Remaining dates skipped after (?:429|5\d\d|Con|Pro|Rea))|retry later$",
    re.IGNORECASE,
)


def _first_month():
    now = dt.datetime.now(ZoneInfo("America/Los_Angeles"))
    return f"{now.year - 1:04d}-{now.month:02d}"


def _check(key, first_month):
    if key == "apps" or re.match(r"sales/[^/]+/SALES/SUMMARY/", key):
        return "quick"
    if "/analytics" in key:
        return "analytics"
    if key.startswith("finance/"):
        period = key.rsplit("/", 1)[-1]
        if re.fullmatch(r"\d{4}-\d{2}", period) and period >= first_month:
            return "quick"
    return "full"


def _classify(key, state, first_month):
    if re.match(
        r"^(401|403)\b|^Remaining dates skipped after 403|^No visible apps|^Apple rejected authentication",
        state,
    ):
        return "access", "Access or authentication issue"
    if state.startswith("No analytics requests visible"):
        return "requests", "No visible request"
    if key.endswith(("/analytics/ONGOING", "/analytics/ONE_TIME_SNAPSHOT")):
        return "requests", "Request creation failed"
    if state == "incomplete" and "/analytics/" in key:
        return "partial", "Incomplete instance"
    if state in _MALFORMED:
        return "malformed-" + _check(key, first_month), state
    if _TRANSIENT.search(state):
        return "retry-" + _check(key, first_month), "Retry later"
    return "review", "Check report details"


def _group(kind):
    if kind in _ACTIONS:
        title, advice, action = _ACTIONS[kind]
    else:
        reason, action = kind.split("-", 1)
        if reason == "retry":
            title = "Retry interrupted checks"
            advice = f"Wait for the connection or Apple service to recover, then use {_CHECKS[action]}."
        else:
            title = "Check damaged downloads"
            advice = f"Use {_CHECKS[action]} to retry missing or invalid files. Review the status CSV if this repeats."
    return {
        "kind": kind,
        "title": title,
        "advice": advice,
        "action": action,
        "count": 0,
        "examples": [],
    }


def _imports(path):
    group = _group("imports")
    try:
        seen = path.stat().st_mtime
        with path.open(encoding="utf-8-sig", newline="", errors="replace") as file:
            rows = csv.reader(file)
            next(rows, None)  # request,error
            for row in rows:
                if not any(field.strip() for field in row):
                    continue
                group["count"] += 1
                if len(group["examples"]) < 3:
                    # File errors often include a full local path. Never expose it here.
                    group["examples"].append(
                        {"key": row[0], "state": "Skipped during export", "seen": seen}
                    )
    except (OSError, csv.Error):
        # An export can be in progress. Retry reading on the next snapshot.
        pass
    return group


def issue_summary(con, root: Path, issues=None):
    """Accept the uncapped, latest-first desktop status query when already available."""
    if issues is None:
        issues = con.execute(
            """select k,state,seen from status
               where state not in ('OK','pending or unavailable')
               and state not like '410 %' and state not like '404 %'
               order by seen desc"""
        )
    groups = {}
    first_month = _first_month()
    for key, state, seen in issues:
        if state in ("OK", "pending or unavailable") or re.match(
            r"^(?:404|410)\b", state
        ):
            continue
        kind, message = _classify(key, state, first_month)
        if kind not in groups:
            groups[kind] = _group(kind)
        group = groups[kind]
        group["count"] += 1
        if len(group["examples"]) < 3:
            code = re.match(r"^[45]\d\d\b", state)
            if code:
                message = f"{code[0]} · {message}"
            if con.execute(
                "select 1 from files where k=? and seen<? limit 1", (key, seen)
            ).fetchone():
                message += " · Earlier copy indexed"
            group["examples"].append({"key": key, "state": message, "seen": seen})
    imports = _imports(root / "Import-errors.csv")
    if imports["count"]:
        groups["imports"] = imports
    return {"groups": list(groups.values()), "importErrors": imports["count"]}
