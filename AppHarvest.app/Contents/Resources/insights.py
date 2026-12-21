"""Queries for the desktop bridge. Only accept the three local report types."""

import datetime as dt
import decimal
import json
import logging
import re
from pathlib import Path

import duckdb


def numeric(value):
    if isinstance(value, decimal.Decimal):
        return float(value)
    if isinstance(value, dt.date):
        return value.isoformat()
    raise TypeError(type(value).__name__)


def read_report(db_path: Path, cmd: dict):
    module = cmd.get("section")
    first = dt.date.fromisoformat(cmd["start"])
    last = dt.date.fromisoformat(cmd["end"])
    app = str(cmd.get("app", ""))
    currency = cmd.get("currency", "")
    if not 0 <= (last - first).days < 366 or not re.fullmatch(
        "[A-Za-z0-9._-]{0,64}", app
    ):
        raise ValueError("Invalid date range or app")
    if currency and not re.fullmatch("[A-Z]{3}", currency):
        raise ValueError("Invalid currency")
    if module not in ("acquisition", "subscriptions", "countries"):
        raise ValueError("Unknown view")
    if not db_path.is_file():
        return {"status": "missing"}
    args = (first.isoformat(), last.isoformat(), app)
    try:
        with duckdb.connect(
            str(db_path),
            read_only=True,
            config={"enable_external_access": "false", "threads": "2"},
        ) as db:
            if module == "acquisition":
                from acquisition import compute
            elif module == "countries":
                from countries import compute

                args += (currency,)
            else:
                from subscriptions import compute
            data = compute(db, *args)
            return {
                "status": "ok",
                "value": json.loads(json.dumps(data, default=numeric, allow_nan=False)),
            }
    except Exception as exc:
        logging.exception("Dashboard query failed for %s", module)
        return {"status": "error", "reason": type(exc).__name__}
