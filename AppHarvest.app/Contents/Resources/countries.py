"""Storefront demand and proceeds from Apple's daily Summary Sales reports.

Reference definitions:
https://developer.apple.com/help/app-store-connect/reference/reporting/summary-sales-report/
https://developer.apple.com/help/app-store-connect/reference/reporting/product-type-identifiers/
"""

from collections import Counter, defaultdict
from datetime import date, timedelta
from decimal import Decimal


def _catalog(db):
    names, skus = {}, defaultdict(set)
    for app_id, name, sku in db.execute(
        """select id, attrs->>'name', attrs->>'sku' from catalog
           where report='apps' and id is not null"""
    ).fetchall():
        names[app_id] = name or app_id
        if sku:
            skus[sku].add(app_id)
    # Do not send ambiguous purchases to an arbitrary app.
    return names, {sku: next(iter(ids)) for sku, ids in skus.items() if len(ids) == 1}


def _sales(db, prior, start, end):
    return db.execute(
        """
        with base as (
           select period >= ? as current_window,
              coalesce(nullif(upper(trim(country)), ''), '??') as market,
              product_id, parent, upper(trim(currency)) as cur, units,
              coalesce(proceeds_per_unit,
                try_cast(fields->>'Developer Proceeds (per unit)' as decimal(24,8))) as rate,
              product_type in ('1','1E','1EP','1EU','1F','1T','F1') as new_unit
           from sales where grain='DAILY' and period between ? and ?
        )
        select current_window,market,product_id,parent,cur,
          coalesce(sum(units) filter (where new_unit and units>0),0),
          coalesce(sum(units) filter (where units>0 and rate>0),0),
          sum(units*rate),
          count(*) filter (where units is null or (units<>0 and rate is null)),
          count(*) filter (where new_unit and units is null)
        from base group by 1,2,3,4,5
        """,
        [start, prior, end],
    ).fetchall()


def compute(db, start, end, app, currency):
    """Return JSON-friendly storefront comparisons for consecutive equal windows."""
    first, last = date.fromisoformat(start), date.fromisoformat(end)
    length = (last - first).days + 1
    if length < 1:
        raise ValueError("The end date must be on or after the start date.")
    prior = (first - timedelta(days=length)).isoformat()
    currency = (currency or "").upper()
    names, skus = _catalog(db)
    # Require full calendar coverage for each vendor before reporting changes.
    # A day with no downloadable report may be unavailable or may have no sales.
    coverage = db.execute(
        """select vendor,
                  count(distinct period) filter (where period>=?),
                  count(distinct period) filter (where period<?)
           from sales where grain='DAILY' and period between ? and ? group by vendor""",
        [start, start, prior, end],
    ).fetchall()
    days = min((row[1] for row in coverage), default=0)
    older_days = min((row[2] for row in coverage), default=0)
    now, before, paid = Counter(), Counter(), Counter()
    app_units, app_paid, candidates = Counter(), Counter(), Counter()
    proceeds = defaultdict(Decimal)
    missing_prices = set()
    invalid_units = False
    for current, country, pid, parent, cur, units, buys, amount, missing, bad in _sales(
        db, prior, start, end
    ):
        owner = pid if pid in names else skus.get(parent)
        if app and owner != app and not (pid == app and owner is None):
            continue
        if bad:
            invalid_units = True
        if not current:
            before[country] += units
            continue
        if missing:
            missing_prices.add(country)
        if owner:
            app_units[country, owner] += units
            app_paid[country, owner] += buys
            candidates[owner] += buys
        now[country] += units
        paid[country] += buys
        # Only show an amount where a row exists in the chosen currency.
        if currency and cur == currency and amount is not None:
            proceeds[country] += amount

    compare = days == length and older_days == length and not invalid_units
    leaders = {}
    for (country, owner), n in app_units.most_common():
        if n > 0:
            leaders.setdefault(country, names[owner])
    countries = set(now)
    if compare:
        countries.update(before)
    markets = []
    for code in sorted(countries):
        amount = proceeds.get(code)
        if not (now[code] or paid[code] or amount or (compare and before[code])):
            continue
        markets.append(
            {
                "code": code,
                "downloads": now[code],
                "previous": before[code] if compare else None,
                "paid": paid[code] if code not in missing_prices else None,
                "amount": float(amount)
                if amount is not None and code not in missing_prices
                else None,
                "leader": leaders.get(code),
            }
        )
    markets.sort(key=lambda m: (-m["downloads"], -int(m["paid"] or 0), m["code"]))
    # Only suggest a pricing check when the same product earned paid units
    # elsewhere. Count all currencies so foreign-currency sales are not hidden.
    pick = None
    if not invalid_units and days == length:
        for (code, owner), n in app_units.most_common():
            if (
                n >= 10
                and code not in missing_prices
                and code != "??"
                and candidates[owner] > 0
                and not app_paid[code, owner]
            ):
                pick = {
                    "code": code,
                    "name": names[owner],
                    "downloads": n,
                    "elsewhere": candidates[owner],
                }
                break
    return {
        "markets": markets,
        "compare": compare,
        "currency": currency,
        "days": days,
        "previous_days": older_days,
        "length": length,
        "start": start,
        "end": end,
        "missing": len(missing_prices),
        "invalid_units": invalid_units,
        "pick": pick,
        "single": bool(app),
    }
