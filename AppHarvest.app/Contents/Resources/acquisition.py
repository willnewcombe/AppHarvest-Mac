"""Event totals from Apple's discovery and download reports, never device sums.

The analytics view already resolves processing-date corrections. Select a single
report variant for each app/date/family before grouping across territories.
"""

from collections import defaultdict

_QUERY = r"""
WITH raw AS (
    SELECT app_id, event_date, report,
           lower(trim(report)) AS name, fields,
           try_cast(fields->>'Counts' AS BIGINT) AS events
    FROM analytics
    WHERE grain='DAILY'
      AND event_date BETWEEN ? AND ?
      AND (?='' OR app_id=?)
      AND regexp_full_match(lower(trim(report)),
          'app store (discovery and engagement|downloads)( standard| detailed)?')
), chosen AS (
    SELECT *, contains(name, 'discovery') AS discovery
    FROM raw
    QUALIFY dense_rank() OVER (
      PARTITION BY app_id, event_date, contains(name, 'discovery')
      ORDER BY CASE WHEN ends_with(name,'standard') THEN 0
                    WHEN ends_with(name,'detailed') THEN 2 ELSE 1 END, report
    )=1
), events AS (
    SELECT app_id, event_date, discovery, events,
           ends_with(name,'detailed') AS detailed,
           lower(trim(fields->>'Source Type')) AS channel,
           lower(trim(fields->>'Event')) AS event_name,
           lower(trim(fields->>'Page Type')) AS page,
           regexp_replace(lower(fields->>'Download Type'),'[^a-z]', '', 'g')
             IN ('firsttimedownload','firsttimedownloads') AS first_time
    FROM chosen WHERE events>=0
)
SELECT app_id, event_date, channel,
       bool_or(discovery), bool_or(NOT discovery), bool_or(detailed),
       sum(events) FILTER (discovery AND event_name='impression'),
       sum(events) FILTER (discovery AND event_name='page view' AND page='product page'),
       sum(events) FILTER (NOT discovery AND first_time),
       sum(events) FILTER (NOT discovery AND first_time AND page='product page'),
       sum(events) FILTER (NOT discovery AND first_time AND page='no page')
FROM events GROUP BY app_id, event_date, channel
"""
_CHANNELS = {
    "app store search": "App Store search",
    "app store browse": "App Store browse",
    "web referrer": "Web referrer",
    "app referrer": "App referrer",
    "institutional purchase": "Institutional purchase",
    "app clip": "App Clip",
    "notification": "Notification",
    "unavailable": "Unavailable",
}
_METRICS = ("impressions", "views", "first", "pageFirst", "direct")


def compute(db, start, end, app):
    """Use product-page downloads and views on common reporting dates for yield."""
    events = db.execute(_QUERY, [start, end, app or "", app or ""]).fetchall()
    coverage = defaultdict(set)
    detailed = False
    for ident, date, _, discovery, downloads, fallback, *_ in events:
        if discovery:
            coverage[(ident, date)].add("views")
        if downloads:
            coverage[(ident, date)].add("downloads")
        detailed |= fallback
    matched = {k for k, groups in coverage.items() if len(groups) == 2}

    def new():
        return {k: None for k in (*_METRICS, "pairedViews", "pairedFirst")}

    totals = new()
    apps = defaultdict(new)
    channels = defaultdict(new)
    for ident, date, source, _, _, _, *values in events:
        if all(value is None for value in values):
            continue
        name = _CHANNELS.get(source, "Other" if source else "Unavailable")
        for bucket in (totals, apps[ident], channels[name]):
            for metric, value in zip(_METRICS, values):
                if value is not None:
                    bucket[metric] = (bucket[metric] or 0) + value
            if (ident, date) in matched:
                for key, value in (
                    ("pairedViews", values[1]),
                    ("pairedFirst", values[3]),
                ):
                    if value is not None:
                        bucket[key] = (bucket[key] or 0) + value
    for ident, date in coverage:
        if ident in apps:
            row = apps[ident]
            row["daily"] = row.get("daily", 0) + 1
            row["matched"] = row.get("matched", 0) + int((ident, date) in matched)
    return dict(
        totals=totals,
        apps=dict(apps),
        channels=dict(channels),
        matched=len(matched),
        daily=len(coverage),
        detailed=detailed,
        dates=sorted({date for _, date in coverage}),
        selected=app or "",
    )
