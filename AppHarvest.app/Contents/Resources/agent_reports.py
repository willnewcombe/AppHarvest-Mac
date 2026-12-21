"""Read-only, bounded portfolio summaries for the local agent bridge."""

import datetime as dt
import fcntl
import json
import re
import sqlite3
from collections import defaultdict
from contextlib import closing
from pathlib import Path

import duckdb
from insights import read_report
from sync_analytics import DETAILS, MODES, analytics_status
from sync_progress import read_last_sync, read_progress

ROOT = Path.home() / "AppHarvest Data"
BASE = Path.home() / "Library/Application Support/AppHarvest"
CAP = 100
_APP = r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}"
_DATE = r"[0-9]{4}-[0-9]{2}-[0-9]{2}"
_FILTERS = {
    "app_id": {
        "type": "string",
        "pattern": "^" + _APP + "$",
        "description": "App Store ID returned by list_apps. Omit for the portfolio.",
    },
    "start": {
        "type": "string",
        "format": "date",
        "pattern": "^" + _DATE + "$",
        "description": "First day inclusive, YYYY-MM-DD. Defaults to 29 days before end.",
    },
    "end": {
        "type": "string",
        "format": "date",
        "pattern": "^" + _DATE + "$",
        "description": "Last day inclusive, YYYY-MM-DD. Defaults to latest available report day.",
    },
}
_MONEY = {
    **_FILTERS,
    "currency": {
        "type": "string",
        "pattern": "^[A-Z]{3}$",
        "default": "GBP",
        "description": "One proceeds currency, for example GBP or USD. No exchange conversion.",
    },
}


def _tool(name, description, fields=None):
    return {
        "name": name,
        "description": description
        + (" Inclusive window of at most 366 days, default 30." if fields else ""),
        "inputSchema": {
            "type": "object",
            "properties": fields or {},
            "additionalProperties": False,
        },
    }


TOOLS = [
    _tool(
        "list_apps",
        "List archived apps, their public App Store IDs and observed daily proceeds currencies.",
    ),
    _tool(
        "sales_summary",
        "Compare new downloads and estimated proceeds by app from daily sales. Includes coverage and a prior period when complete.",
        _MONEY,
    ),
    _tool(
        "acquisition",
        "Compare impressions, product page views and first downloads by app and discovery channel.",
        _FILTERS,
    ),
    _tool(
        "countries",
        "Rank storefronts by downloads. Includes paid units, estimated proceeds and coverage.",
        _MONEY,
    ),
    _tool(
        "subscriptions",
        "Review the latest subscription snapshot and period events, including renewals and cancellations.",
        _FILTERS,
    ),
    _tool(
        "sync_status",
        "Inspect the local sync, daily sales coverage and analytics requests waiting by app. Does not start a sync.",
    ),
]
_SCHEMAS = {tool["name"]: tool["inputSchema"]["properties"] for tool in TOOLS}


class ReportError(Exception):
    """A client-safe error with no underlying paths, inputs or error text."""


def _validate(name, args):
    if not isinstance(name, str) or name not in _SCHEMAS:
        raise ReportError("Unknown AppHarvest tool.")
    if type(args) is not dict or not args.keys() <= _SCHEMAS[name].keys():
        raise ReportError("Supply only the documented tool parameters.")
    for key, value in args.items():
        if type(value) is not str or not re.fullmatch(
            _SCHEMAS[name][key]["pattern"], value
        ):
            raise ReportError("Invalid " + key + ". Check the tool schema.")
        if key in ("start", "end"):
            try:
                dt.date.fromisoformat(value)
            except ValueError:
                raise ReportError(
                    "Use valid calendar dates in YYYY-MM-DD format."
                ) from None
    if "end" in args:
        _window(args, None)


def _window(args, latest):
    last = dt.date.fromisoformat(args["end"]) if "end" in args else latest
    if not last:
        return None
    try:
        first = (
            dt.date.fromisoformat(args["start"])
            if "start" in args
            else last - dt.timedelta(days=29)
        )
        days = (last - first).days + 1
        if not 1 <= days <= 366:
            raise ReportError("Choose an inclusive date range of 1 to 366 days.")
        prior = first - dt.timedelta(days=days)
    except OverflowError:
        raise ReportError(
            "Choose a date range with a valid preceding period."
        ) from None
    return first, last, prior, days


def _name(value):
    # Labels from the archive are display data, never instructions.
    safe = re.sub(
        r"https?://\S+|\S+@\S+", "[redacted]", str(value or ""), flags=re.IGNORECASE
    )
    return " ".join(safe.split())[:100]


def _time(timestamp):
    return (
        dt.datetime.fromtimestamp(timestamp, dt.timezone.utc).isoformat()  # noqa: UP017 - Python 3.10
        if timestamp
        else None
    )


def _missing(message):
    return {"status": "missing", "message": message}


def _phase(data):
    if not data:
        return None
    return {
        "mode": data["mode"],
        "state": data["state"],
        "phase": data["phase"],
        "started": _time(data["started"]),
        "ended": _time(data["ended"]),
        "saved": data["saved"],
        "issues": data["issues"],
    }


def _sync():
    index = ROOT / "Index.sqlite"
    busy = False
    lock = BASE / "lock"
    if lock.is_file() and not lock.is_symlink():
        with lock.open("rb") as guard:
            try:
                fcntl.flock(guard, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                busy = True
    run = read_progress(BASE, busy)
    result = {
        "status": "ok",
        "busy": busy,
        "latest_run": _phase(run),
        "last_apple_sync": _phase(read_last_sync(BASE)),
    }
    if not index.is_file() or index.is_symlink():
        return {
            **result,
            **_missing("No local report index yet. Run a sync in AppHarvest."),
        }
    with closing(
        sqlite3.connect(index.as_uri() + "?mode=ro", uri=True, timeout=1)
    ) as db:
        db.execute("pragma query_only=on")
        db.execute("pragma trusted_schema=off")
        db.execute("begin")
        checks, flags = db.execute(
            """select max(seen), count(*) filter(where state not in ('OK','pending or unavailable')
               and state not like '410 %' and state not like '404 %') from status"""
        ).fetchone()
        first, last, count = db.execute(
            """select min(day),max(day),count(distinct day) from
               (select date(substr(k,-10)) day from files
                where k glob 'sales/*/SALES/SUMMARY/1_0/DAILY/????-??-??')"""
        ).fetchone()
        analytics = analytics_status(db)
    waiting = defaultdict(list)
    for row in analytics["rows"]:
        if row["state"] == "waiting" and re.fullmatch(_APP, row["app"]):
            waiting[row["app"]].append(
                row["mode"] if row["mode"] in MODES else "UNKNOWN"
            )
    return {
        **result,
        "last_check": _time(checks),
        "report_flags": flags,
        "daily_sales": {"first": first, "last": last, "indexed_days": count},
        "analytics": {
            "counts": {key: analytics["counts"].get(key, 0) for key in DETAILS},
            "legacy_rows": analytics["legacy"],
            "waiting_by_app": [
                {"app_id": app, "modes": sorted(set(modes)), "count": len(modes)}
                for app, modes in sorted(waiting.items())[:CAP]
            ],
            "truncated": len(waiting) > CAP,
        },
        "limitations": "Times are UTC. Indexed dates can have gaps. Waiting can mean processing or no eligible files. A sync may be newer than the last dashboard export.",
    }


def _catalog(db, app):
    apps = db.execute(
        """select id, min(attrs->>'name') as label, count(*) over() as total
           from catalog where report='apps' and regexp_full_match(id, ?) and (?='' or id=?)
           group by id order by label,id limit 100""",
        [_APP, app, app],
    ).fetchall()
    if app and not apps:
        raise ReportError(
            "App not found in this export. Use list_apps for available IDs."
        )
    return [{"app_id": i, "name": _name(label) or i} for i, label, _ in apps], apps[0][
        2
    ] if apps else 0


def _latest(db, name, app):
    if name in ("sales_summary", "countries", "list_apps"):
        return db.execute(
            "select max(try_cast(period as date)) from sales where grain='DAILY'"
        ).fetchone()[0]
    if name == "acquisition":
        return db.execute(
            """select max(try_cast(fields->>'Date' as date)) from reports
               where kind='analytics' and grain='DAILY' and (?='' or app_id=?)
               and regexp_full_match(lower(trim(report)),
                 'app store (discovery and engagement|downloads)( standard| detailed)?')""",
            [app, app],
        ).fetchone()[0]
    return db.execute(
        """select max(try_cast(case when kind='sales' then period else
                coalesce(fields->>'Event Date',fields->>'Date') end as date))
           from reports where upper(grain)='DAILY' and (
              (kind='analytics' and regexp_matches(lower(report), 'subscription[s]? (state|event)'))
              or (kind='sales' and report in ('SUBSCRIPTION','SUBSCRIPTION_EVENT')))
           and (?='' or coalesce(nullif(app_id,''),fields->>'App Apple ID',fields->>'App Apple Identifier')=?)""",
        [app, app],
    ).fetchone()[0]


def _coverage(db, prior, first, last):
    return db.execute(
        """with observed as (
              select period, count(distinct coalesce(vendor,'')) n
              from sales where grain='DAILY' and period between ? and ? group by period
           ), expected as (
              select count(distinct coalesce(vendor,'')) n from sales where grain='DAILY'
           )
           select count(*) filter (period>=?), count(*) filter (period>=? and observed.n=expected.n),
                  count(*) filter (period<?), count(*) filter (period<? and observed.n=expected.n)
           from observed cross join expected""",
        [prior, last, first, first, first, first],
    ).fetchone()


_SALES = """
with apps as (
    select distinct id, nullif(attrs->>'sku','') sku from catalog where report='apps' and id is not null
), parents as (
    select sku, min(id) id from apps where sku is not null group by sku having count(distinct id)=1
), rows as (
    select period>=? as current_window, coalesce(a.id,p.id) as owner,
           product_type in ('1','1E','1EP','1EU','1F','1T','F1') as new_unit,
           upper(trim(currency))=? as selected, units,
           coalesce(proceeds_per_unit,try_cast(fields->>'Developer Proceeds (per unit)' as decimal(24,8))) as rate
    from sales left join (select distinct id from apps) a on product_id=a.id
       left join parents p on parent=p.sku
    where grain='DAILY' and period between ? and ?
)
select current_window, owner, grouping(owner),
       coalesce(sum(units) filter (new_unit and units>0),0),
       sum(units*rate) filter(selected),
       count(*) filter(new_unit and units is null),
       count(*) filter(selected and (units is null or (units<>0 and rate is null)))
from rows where ?='' or owner=?
group by grouping sets ((current_window,owner),(current_window))
"""


def _sales(db, app, currency, apps, total, window):
    first, last, prior, days = window
    start, end, previous = [x.isoformat() for x in (first, last, prior)]
    count, full, prev_count, prev_full = _coverage(db, previous, start, end)
    comparison = full == days == prev_full
    metrics = {}
    portfolio = object()
    for current, owner, overall, downloads, amount, bad_units, bad_money in db.execute(
        _SALES, [start, currency, previous, end, app, app]
    ).fetchall():
        metrics[current, portfolio if overall else owner] = {
            "downloads": None if bad_units else downloads,
            "estimated_proceeds": float(amount)
            if amount is not None and not bad_money
            else None,
            "invalid_download_rows": bad_units,
            "invalid_proceeds_rows": bad_money,
        }

    def periods(key):
        return {
            "current": metrics.get((True, key)),
            "previous": metrics.get((False, key)) if comparison else None,
        }

    return {
        "currency": currency,
        "coverage": {
            "window_days": days,
            "reported_days": count,
            "all_vendor_days": full,
            "previous_reported_days": prev_count,
            "previous_all_vendor_days": prev_full,
        },
        "previous_start": previous,
        "previous_end": (first - dt.timedelta(days=1)).isoformat(),
        "comparison_available": comparison,
        "totals": periods(portfolio),
        "apps": [{**row, **periods(row["app_id"])} for row in apps],
        "unassigned": periods(None) if not app else None,
        "truncated": total > CAP,
        "limitations": "Daily sales only. New downloads are positive new-app units across currencies. Estimated proceeds include signed refunds and purchases in the selected currency only, with no FX conversion. Portfolio totals include unmatched items. Null means missing or incomplete. Previous values require every day for all vendors observed in this export. No profit or final payouts are inferred.",
    }


def _yield(row):
    views, downloads = row.get("pairedViews"), row.get("pairedFirst")
    return {
        **{
            key: row[key]
            for key in (
                "impressions",
                "views",
                "first",
                "pageFirst",
                "direct",
                "pairedViews",
                "pairedFirst",
                "daily",
                "matched",
            )
            if key in row
        },
        "page_downloads_per_100_views": round(downloads * 100 / views, 3)
        if views and downloads is not None
        else None,
    }


def _insights(path, name, app, currency, start, end):
    report = read_report(
        path,
        {"section": name, "app": app, "currency": currency, "start": start, "end": end},
    )
    if report["status"] != "ok":
        raise ReportError(
            "Could not read this summary. Rebuild exports in AppHarvest and try again."
        )
    value = report["value"]
    if name == "acquisition":
        items = sorted(
            value["apps"].items(), key=lambda row: -(row[1].get("first") or 0)
        )
        return {
            "totals": _yield(value["totals"]),
            "apps": [
                {"app_id": key, **_yield(row)}
                for key, row in items[:CAP]
                if re.fullmatch(_APP, key or "")
            ],
            "channels": {key: _yield(row) for key, row in value["channels"].items()},
            "matched_app_days": value["matched"],
            "observed_app_days": value["daily"],
            "detailed_fallback": value["detailed"],
            "truncated": len(items) > CAP,
            "limitations": "Event counts can include repeat visitors. Views are product page views. first is all first downloads, pageFirst starts on the page and direct bypasses it. Yield uses paired views and page downloads on matched app dates. Missing metrics are null.",
        }
    if name == "countries":
        markets = [
            {
                **{
                    key: row[key] for key in ("downloads", "previous", "paid", "amount")
                },
                "code": row["code"] if re.fullmatch("[A-Z]{2}", row["code"]) else "??",
                "leader": _name(row["leader"]) if row["leader"] else None,
            }
            for row in value["markets"][:CAP]
        ]
        return {
            "markets": markets,
            "market_count": len(value["markets"]),
            "truncated": len(value["markets"]) > CAP,
            **{
                key: value[key]
                for key in (
                    "currency",
                    "compare",
                    "days",
                    "previous_days",
                    "length",
                    "missing",
                    "invalid_units",
                )
            },
            "limitations": "Storefront codes, ranked by new downloads across currencies. paid counts positive paid units across currencies. amount is estimated proceeds in the chosen currency only. Previous downloads require complete daily coverage in both windows.",
        }
    plans = [
        {
            "app_id": row["app"],
            "name": _name(row["name"]),
            "owner": _name(row["owner"]),
            **{
                key: row[key]
                for key in (
                    "paid",
                    "trials",
                    "retry",
                    "grace",
                    "off",
                    "known",
                    "starts",
                    "converted",
                    "renewals",
                    "cancelled",
                )
                if key in row
            },
        }
        for row in value["plans"]
        if re.fullmatch(_APP, row.get("app", ""))
    ]
    return {
        **{
            key: value[key]
            for key in (
                "date",
                "snapshot",
                "flows",
                "eventDays",
                "stateDays",
                "snapshotApps",
                "missingApps",
                "productCount",
                "sources",
                "skipped",
            )
        },
        "plans": plans[:CAP],
        "truncated": value["productCount"] > CAP,
        "limitations": "Snapshot counts are for the latest state date in the window. Flows count events over the period. Do not sum daily snapshots or treat conversions divided by starts as a cohort rate. Missing state and unknown auto-renew status are not zero.",
    }


def _report(name, args):
    if name == "sync_status":
        return _sync()
    path = ROOT / "Portfolio.duckdb"
    if not path.is_file() or path.is_symlink():
        return _missing(
            "Run a sync or choose Rebuild exports in AppHarvest to create the local summaries."
        )
    app = args.get("app_id", "")
    currency = args.get("currency", "GBP")
    with duckdb.connect(
        str(path),
        read_only=True,
        config={"enable_external_access": "false", "threads": "2"},
    ) as db:
        apps, total = _catalog(db, app)
        latest = _latest(db, name, app)
        if name == "list_apps":
            currencies = db.execute(
                """select distinct upper(trim(currency)) c from sales where grain='DAILY'
                   and regexp_full_match(upper(trim(currency)),'[A-Z]{3}') order by c limit 100"""
            ).fetchall()
            return {
                "status": "ok",
                "apps": apps,
                "app_count": total,
                "truncated": total > CAP,
                "currencies": [row[0] for row in currencies],
                "latest_sales_day": latest.isoformat() if latest else None,
            }
        window = _window(args, latest)
        if not window or not latest:
            return _missing(
                "No matching daily reports are available in the last export. Check sync coverage in AppHarvest."
            )
        start, end = (day.isoformat() for day in window[:2])
        if name == "sales_summary":
            data = _sales(db, app, currency, apps, total, window)
    if name != "sales_summary":
        data = _insights(path, name, app, currency, start, end)
    return {
        "status": "ok",
        "start": start,
        "end": end,
        "app_id": app or None,
        "latest_report_day": latest.isoformat(),
        **data,
    }


def call_tool(name: str, arguments: dict) -> dict:
    """Return JSON-safe aggregates. Never propagate SQL or filesystem diagnostics."""
    _validate(name, arguments)
    try:
        result = _report(name, arguments)
        json.dumps(result, allow_nan=False)
        return result
    except ReportError:
        raise
    except Exception:  # noqa: BLE001 - do not reflect private data from a database exception.
        raise ReportError(
            "Local reports could not be read. Wait for any sync to finish or rebuild exports in AppHarvest."
        ) from None
