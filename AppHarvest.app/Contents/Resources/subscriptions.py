"""Subscription snapshots and flows. All queries run against the local archive.

Apple field definitions:
https://developer.apple.com/documentation/analytics-reports/subscription-state
https://developer.apple.com/documentation/analytics-reports/subscription-event
https://developer.apple.com/help/app-store-connect/reference/reporting/subscription-report/
https://developer.apple.com/help/app-store-connect/reference/reporting/subscription-event-report/
"""

import json
import re
from collections import Counter, defaultdict
from datetime import date

# The general analytics view partitions by Date. Apple's Subscription Event
# field is Event Date, so rank the complete instances here on the correct date.
# Dense ranking retains all segments within the winning instance.
_SQL = """
with src as (
    select kind, report, period, meta, fields,
           coalesce(nullif(app_id,''), fields->>'App Apple ID',
                    fields->>'App Apple Identifier') as aid,
           case when kind='sales' then period
                else coalesce(fields->>'Event Date',fields->>'Date') end as day,
           case when kind='sales' then 'legacy'
                when lower(report) like '%detailed%' then 'detailed'
                else 'standard' end as edition,
           case when lower(report) like '%event%' then 'event'
                else 'state' end as family
    from reports
    where upper(grain)='DAILY' and (
        (kind='analytics' and regexp_matches(lower(report), 'subscription[s]? (state|event)'))
        or (kind='sales' and report in ('SUBSCRIPTION','SUBSCRIPTION_EVENT'))
    )
)
select aid, day, family, edition, fields
from src where day between ? and ? and (aid=? or ?='')
qualify dense_rank() over (
    partition by aid,day,family,edition
    order by period desc, meta->>'instance' desc,report desc
)=1
"""
_PRIORITY = ("standard", "legacy", "detailed")
_STATE_MAP = {
    "paid offers": "paid",
    "full price": "paid",
    "preserved price": "paid",
    "contingent price": "paid",
    "free trials": "trials",
    "billing retry": "retry",
    "grace period": "grace",
    "suspended": "suspended",
    # The churned snapshot spans up to two years. It is never a period loss.
    "voluntarily churned": "historical",
    "involuntarily churned": "historical",
}
_GROUPS = {
    "paid subscription starts": "starts",
    "paid subscriptions from offers": "converted",
    "renewals": "renewals",
    "voluntary churn": "cancelled",
    "involuntary churn": "cancelled",
    "recoveries from billing issue": "recovered",
    "offer starts": "offers",
    "commitment-based payments": "instalments",
    "offer renewals": "offer_renewals",
    "extensions": "other",
    "exits": "other",
    "entered billing issue": "other",
}
_LEGACY_BASE = {
    "active standard price subscriptions": "paid",
    "active subscriptions": "paid",
    "active free trials": "trials",
    "active pay up front subscriptions": "paid",
    "active pay as you go subscriptions": "paid",
    "billing retry": "retry",
    "grace period": "grace",
}


def norm(s):
    return " ".join(str(s or "").casefold().split())


def count_value(value):
    text = str(value if value is not None else "").strip()
    if not re.fullmatch(r"\d+", text):
        raise ValueError()
    return int(text)


def legacy_state(row):
    metrics = Counter()
    for key, raw in row.items():
        field = norm(key)
        metric = _LEGACY_BASE.get(field)
        if not metric and field.endswith(
            (
                "offer subscriptions",
                "offer code subscriptions",
                "win-back offers",
                "win-back offer subscriptions",
            )
        ):
            stripped = field.removeprefix("active ")
            if stripped.startswith("free trial "):
                metric = "trials"
            if stripped.startswith(("pay up front ", "pay as you go ")):
                metric = "paid"
        if metric and raw not in ("", None):
            metrics[metric] += count_value(raw)
    if not metrics:
        raise ValueError()
    return metrics


def state_metrics(row, edition):
    if edition == "legacy":
        return legacy_state(row)
    key = _STATE_MAP[norm(row["State Metric"])]
    quantity = count_value(row["Counts"])
    values = Counter({key: quantity})
    renew = norm(row.get("Auto-Renew Status"))
    if key == "paid" and renew in ("auto-renew on", "auto-renew off"):
        values["classified"] = quantity
        if renew == "auto-renew off":
            values["off"] = quantity
    return values


def event_metrics(row, edition):
    if edition == "legacy":
        event = norm(row["Event"])
        key = "other"
        quantity = count_value(row["Quantity"])
        if event == "subscribe":
            key = "starts"
        elif event == "renew":
            key = "renewals"
        elif event.startswith(("cancel", "canceled", "cancelled")):
            key = "cancelled"
        elif event.startswith("paid subscription from "):
            key = "converted"
        elif event.startswith(
            (
                "start introductory",
                "start promotional",
                "start offer code",
                "start win-back",
            )
        ):
            key = "offers"
        elif event.startswith("refund"):
            key = "refunds"
    else:
        subtype = norm(row.get("Event Sub Type"))
        key = _GROUPS.get(norm(row.get("Event Grouping")))
        quantity = count_value(row["Counts"])
        if subtype.startswith("refunds from "):
            key = "refunds"
        elif not key:
            if subtype.endswith("subscription starts"):
                key = "starts"
            elif subtype.startswith(("voluntary churn from", "involuntary churn from")):
                key = "cancelled"
            elif subtype.endswith(
                ("from free trial", "from paid offer")
            ) and subtype.startswith(("full price from", "contingent price from")):
                key = "converted"
            elif subtype in ("free trial starts", "paid offer starts"):
                key = "offers"
            elif subtype.startswith(
                ("full price renew", "contingent price renew", "preserved price renew")
            ):
                key = "renewals"
            elif subtype:
                key = "other"
            else:
                raise ValueError()
    if edition == "legacy" and not event:
        raise ValueError()
    return Counter({key: quantity})


def status(metrics):
    if metrics is None:
        return {}
    return {
        "paid": metrics["paid"],
        "trials": metrics["trials"],
        "retry": metrics["retry"],
        "grace": metrics["grace"],
        "off": metrics["off"] if metrics["classified"] else None,
        "known": metrics["classified"],
    }


def compute(db, start, end, app=""):
    """Return the latest observed state and events from the requested dates."""
    if not start or not end:
        return {}
    first = date.fromisoformat(start)
    final = date.fromisoformat(end)
    if final < first:
        return {}
    grouped = defaultdict(lambda: defaultdict(lambda: defaultdict(Counter)))
    names = {}
    app_names = {}
    skipped = 0
    stmt = db.execute(_SQL, [start, end, app or "", app or ""])
    while batch := stmt.fetchmany(2048):
        for aid, day, family, edition, payload in batch:
            try:
                if not aid:
                    raise ValueError()
                date.fromisoformat(day)
                row = json.loads(payload) if isinstance(payload, str) else payload
                qty = (state_metrics if family == "state" else event_metrics)(
                    row, edition
                )
            except (ValueError, KeyError, TypeError):
                skipped += 1
                continue
            product = (
                row.get("Subscription Identifier")
                or row.get("Subscription Apple ID")
                or row.get("Subscription Name")
                or "Unknown plan"
            )
            key = (str(aid), str(product))
            names[key] = str(row.get("Subscription Name") or product)
            app_names[aid] = str(row.get("App Name") or aid)
            grouped[(family, aid, day)][edition][key].update(qty)

    # A given day may be present in Analytics and Sales & Trends, or both
    # analytics variants. Use one edition for each app/day and never add copies.
    sources = Counter()
    snapshots = defaultdict(lambda: defaultdict(Counter))
    events = defaultdict(Counter)
    event_days = set()
    for (family, aid, day), editions in grouped.items():
        edition = next(e for e in _PRIORITY if e in editions)
        sources[edition] += 1
        if family == "event":
            event_days.add(day)
        for key, values in editions[edition].items():
            target = snapshots[day][key] if family == "state" else events[key]
            target.update(values)
    latest = max(snapshots, default=None)
    recent = snapshots.get(latest, {})
    total = Counter()
    for values in recent.values():
        total.update(values)
    flows = Counter()
    for values in events.values():
        flows.update(values)
    plans = []
    for key in set(recent) | set(events):
        counts = events.get(key)
        plans.append(
            {
                "app": key[0],
                "name": names[key],
                "owner": app_names[key[0]],
                **status(recent.get(key)),
                **(
                    {
                        k: counts[k]
                        for k in ("starts", "converted", "renewals", "cancelled")
                    }
                    if counts is not None
                    else {}
                ),
            }
        )
    plans.sort(
        key=lambda x: (-x.get("paid", 0), -x.get("renewals", 0), x["owner"], x["name"])
    )
    all_apps = {key[0] for day in snapshots.values() for key in day}
    all_apps.update(k[0] for k in events)
    latest_apps = {key[0] for key in recent}
    return {
        "date": latest,
        "snapshot": status(total if recent else None),
        "flows": dict(flows),
        "eventDays": len(event_days),
        "stateDays": len(snapshots),
        "snapshotApps": len(latest_apps),
        "missingApps": len(all_apps - latest_apps),
        "start": start,
        "end": end,
        "plans": plans[:100],
        "productCount": len(plans),
        "sources": dict(sources),
        "skipped": skipped,
    }
