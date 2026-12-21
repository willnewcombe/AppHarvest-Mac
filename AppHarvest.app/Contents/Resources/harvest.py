"""Manual App Store Connect archive. Only POSTs analytics report requests."""

import datetime as dt
import fcntl
import gzip
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import sys
import threading
import time
import zlib
from pathlib import Path
from urllib.parse import quote
from zoneinfo import ZoneInfo

import jwt
import requests
from urllib3.exceptions import HTTPError as TransportError

from export import export
from sync_progress import SyncProgress

HOME = Path.home()
BASE = HOME / "Library/Application Support/AppHarvest"
ROOT = HOME / "AppHarvest Data"
HOST = "https://api.appstoreconnect.apple.com"
DAY = dt.timedelta(days=1)
ROUTES = json.loads(Path(__file__).with_name("routes.json").read_text())


def today():
    return dt.datetime.now(ZoneInfo("America/Los_Angeles")).date()


def setup():
    from keyring.backends.macOS import Keyring

    vault = Keyring()
    cfg = BASE / "account.json"
    if cfg.exists() and "--setup" not in sys.argv:
        c = json.loads(cfg.read_text())
        key = vault.get_password("AppHarvest", c["key"])
        if key:
            return c, key
    if not sys.stdin.isatty():
        raise SystemExit(
            "No saved key available. Choose Settings > Change key to reconnect."
        )
    print("Use an App Store Connect team key. Admin enables new Analytics requests.")
    issuer = input("Issuer ID: ").strip()
    kid = input("Key ID: ").strip()
    vendors = input("Vendor number(s), comma separated: ").replace(" ", "").split(",")
    if (
        not issuer
        or not kid
        or not all(re.fullmatch("[A-Za-z0-9-]+", v) for v in vendors)
    ):
        raise SystemExit("Check IDs and vendor numbers.")
    file = subprocess.check_output(
        [
            "osascript",
            "-e",
            'POSIX path of (choose file with prompt "Choose your App Store Connect AuthKey .p8")',
        ],
        text=True,
    ).rstrip("\n")
    key = Path(file).read_text().strip()
    jwt.encode({"iss": issuer}, key, algorithm="ES256")
    c = {"issuer": issuer, "key": kid, "vendors": vendors}
    vault.set_password("AppHarvest", kid, key)
    cfg.write_text(json.dumps(c))
    return c, key


def months(d, n):
    for off in range(n - 1, -1, -1):
        y, m = divmod(d.year * 12 + d.month - 1 - off, 12)
        yield f"{y:04}-{m + 1:02}"


def plan(d):
    days = [str(d - i * DAY) for i in range(365, 0, -1)]
    weeks = [
        str(d - i * DAY) for i in range(364, 0, -1) if (d - i * DAY).weekday() == 6
    ]
    dates = {
        "DAILY": days,
        "WEEKLY": weeks,
        "MONTHLY": list(months(d, 13))[:-1],
        "YEARLY": [str(i) for i in range(d.year - 10, d.year)],
    }
    for t in (
        "SALES",
        "PRE_ORDER",
        "SUBSCRIPTION",
        "SUBSCRIPTION_EVENT",
        "SUBSCRIBER",
        "SUBSCRIPTION_OFFER_CODE_REDEMPTION",
        "WIN_BACK_ELIGIBILITY",
        "FIRST_ANNUAL",
        "INSTALLS",
        "NEWSSTAND",
    ):
        for f, ds in dates.items():
            types = [("SUMMARY", "1_0")]
            if t == "INSTALLS":
                types = {
                    "MONTHLY": [(x, "1_2") for x in ("SUMMARY", "DETAILED")],
                    "YEARLY": [
                        (x, v)
                        for x in (
                            "SUMMARY_CHANNEL",
                            "SUMMARY_INSTALL_TYPE",
                            "SUMMARY_TERRITORY",
                            "DETAILED",
                        )
                        for v in ("1_1", "1_0")
                    ],
                }.get(f, [])
            elif t == "NEWSSTAND":
                types = [("DETAILED", "1_0")] if f in ("DAILY", "WEEKLY") else []
            elif t == "FIRST_ANNUAL":
                types = {
                    "DAILY": [("DETAILED", "1_0")],
                    "YEARLY": [("SUMMARY", "1_0")],
                }.get(f, [])
            elif t not in ("SALES", "PRE_ORDER"):
                types = (
                    [
                        (
                            "DETAILED" if t == "SUBSCRIBER" else "SUMMARY",
                            "1_3"
                            if t in ("SUBSCRIPTION", "SUBSCRIBER", "SUBSCRIPTION_EVENT")
                            else "1_0",
                        )
                    ]
                    if f == "DAILY"
                    else []
                )
            for sub, v in types:
                for date in ds:
                    yield {
                        "reportType": t,
                        "reportSubType": sub,
                        "version": v,
                        "frequency": f,
                        "reportDate": date,
                    }


class Pause(Exception):
    pass


class Problem(Exception):
    pass


def warning_summary(error):
    # Apple can echo vendor numbers, request IDs and signed URLs in error details.
    # Preserve details in the local status index, never in the live activity log.
    code = re.match(r"^([45]\d\d)\b", str(error))
    if code:
        return f"Apple returned {code[1]}. See the Sync centre for details."
    if isinstance(error, Pause):
        return "Apple or the network interrupted this run. Try again later."
    return "Some reports could not be checked. See the Sync centre for details."


class Apple:
    def __init__(self, c, key, *, read_only=False, tracker=None):
        self.c, self.key = c, key
        self.read_only = read_only
        self.tracker = tracker
        self.session = requests.Session()
        self.token = None
        self.exp = 0
        self.session.trust_env = False

    def call(self, path, params=None, data=None, download=False):
        if data is not None and (
            self.read_only or download or path != "/v1/analyticsReportRequests"
        ):
            raise Problem("This Apple write is disabled")
        url = path if path.startswith("https://") else HOST + path
        if not url.startswith(HOST + "/") and not (
            download and url.startswith("https://")
        ):
            raise Problem("Invalid host")
        for attempt in range(5):
            h = {"Accept-Encoding": "identity"}
            if not download:
                now = int(time.time())
                if now >= self.exp - 60:
                    self.exp = now + 900
                    self.token = jwt.encode(
                        {
                            "iss": self.c["issuer"],
                            "iat": now,
                            "exp": self.exp,
                            "aud": "appstoreconnect-v1",
                        },
                        self.key,
                        algorithm="ES256",
                        headers={"kid": self.c["key"], "typ": "JWT"},
                    )
                h["Authorization"] = "Bearer " + self.token
            try:
                r = self.session.request(
                    "POST" if data is not None else "GET",
                    url,
                    headers=h,
                    params=params,
                    json=data,
                    allow_redirects=download,
                    timeout=(15, 120),
                    stream=True,
                )
                with r:
                    status = r.status_code
                    if status == 200 or status == 201:
                        return (
                            r.raw.read(decode_content=False)
                            if download
                            or path in ("/v1/salesReports", "/v1/financeReports")
                            else r.json()
                        )
                    if status == 401 and not download:
                        raise SystemExit(
                            "Apple rejected authentication. Check the team key, IDs and Mac clock. Use --setup to change keys."
                        )
                    if status not in (429, 500, 502, 503, 504):
                        try:
                            err = r.json()["errors"][0]
                            detail = (
                                err.get("code", "") + " " + err.get("detail", "")[:220]
                            )
                        except (
                            ValueError,
                            KeyError,
                            IndexError,
                            TypeError,
                            AttributeError,
                        ):
                            detail = ""
                        raise Problem(
                            str(status) + " " + ("segment" if download else detail)
                        )
                    # One report can fail persistently for a particular period.
                    # Retry the date briefly, then move to the next period.
                    if (
                        status >= 500
                        and attempt >= 2
                        and path in ("/v1/salesReports", "/v1/financeReports")
                    ):
                        raise Problem(f"{status} retry later")
                    delay = r.headers.get("Retry-After", "")
                    delay = int(delay) if delay.isdigit() else 2 ** (attempt + 1)
            except (
                requests.RequestException,
                TransportError,
                OSError,
                ValueError,
            ) as e:
                status = type(e).__name__
                delay = 2**attempt
            if data or attempt == 4 or delay > 120:
                if status == 429 or status in ("ConnectionError", "ReadTimeout"):
                    raise Pause(
                        "Network or rate limit ("
                        + str(status)
                        + "). Run Sync again later."
                    )
                raise Problem(str(status) + " retry later")
            print(
                f"  Apple request returned {status}. Waiting {delay}s before retrying.",
                flush=True,
            )
            if self.tracker:
                self.tracker.retry(status, attempt + 1, delay)
            try:
                time.sleep(delay)
            finally:
                if self.tracker:
                    self.tracker.retry()

    def pages(self, path, params=None):
        seen = set()
        while path:
            if path in seen:
                raise Problem("Repeated pagination link")
            seen.add(path)
            obj = self.call(path, params)
            yield obj
            path = (
                (obj.get("links") or {}).get("next") if isinstance(obj, dict) else None
            )
            params = None

    def items(self, path):
        return [
            item for page in self.pages(path, {"limit": 200}) for item in page["data"]
        ]


class Archive:
    def __init__(
        self,
        root,
        api,
        *,
        read_only=False,
        quick=False,
        analytics_only=False,
        tracker=None,
    ):
        self.root, self.api = root, api
        self.tracker = tracker
        self.analytics_only = analytics_only
        self.read_only = (
            analytics_only or read_only or getattr(api, "read_only", None) is True
        )
        self.quick = quick and not analytics_only
        self.last_print = 0
        (root / "Raw").mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(root / "Index.sqlite")
        self.db.executescript("""
        create table if not exists files(k text, digest text, meta text, seen real, primary key(k,digest));
        create table if not exists status(k text primary key, state text, seen real);
        """)
        self.count = 0
        self.issues = []
        self.progress = "Starting"
        self.last_activity = time.monotonic()

    def activity(self, label):
        self.progress = label
        if self.tracker:
            self.tracker.activity(label)
        now = time.monotonic()
        if now - self.last_print >= 5:
            print(" ", label, flush=True)
            self.last_print = now

    def watch(self, stop):
        last = time.monotonic()
        while not stop.wait(0.5):
            if self.tracker:
                self.tracker.flush()
            if time.monotonic() - last < 15:
                continue
            last = time.monotonic()
            idle = int(time.monotonic() - self.last_activity)
            if idle >= 15:
                print(
                    f"  {self.progress} | {self.count} saved | {idle}s since last index update",
                    flush=True,
                )

    def mark(self, k, state):
        self.last_activity = time.monotonic()
        self.db.execute(
            "insert or replace into status values(?,?,?)", (k, state, time.time())
        )
        self.db.commit()

    def issue(self, k, e):
        self.mark(k, str(e))
        self.issues.append((k, str(e)))
        if self.tracker:
            self.tracker.count("issues")
        if len(self.issues) <= 12:
            group = self.tracker.current["label"] if self.tracker else "Reports"
            print("  Check:", group, warning_summary(e))

    def recent(self, k, days):
        r = self.db.execute("select state,seen from status where k=?", (k,)).fetchone()
        return r and r[0] == "OK" and time.time() - r[1] < days * 86400

    def exists(self, k):
        row = self.db.execute(
            "select digest from files where k=? order by seen desc limit 1", (k,)
        ).fetchone()
        return row and (self.root / "Raw" / row[0][:2] / row[0]).is_file()

    def group_present(self, group):
        # A cached instance can be incomplete if a raw file was moved.
        digests = self.db.execute(
            "select digest from files where k >= ? and k < ?",
            (group + "/", group + "0"),
        ).fetchall()
        return bool(digests) and all(
            (self.root / "Raw" / digest[:2] / digest).is_file() for (digest,) in digests
        )

    def save(self, k, blob, **meta):
        if not blob:
            raise Problem("Empty file")
        if meta["kind"] != "catalog":
            try:
                body = gzip.decompress(blob) if blob.startswith(b"\x1f\x8b") else blob
            except (EOFError, OSError, zlib.error):
                raise Problem("Damaged gzip")
            if not body.strip() or body.lstrip()[:1] in (b"<", b"{"):
                raise Problem("Unexpected report format")
        digest = hashlib.sha256(blob).hexdigest()
        p = self.root / "Raw" / digest[:2] / digest
        p.parent.mkdir(exist_ok=True)
        if not p.exists():
            tmp = p.with_suffix(".part")
            tmp.write_bytes(blob)
            tmp.replace(p)
        self.db.execute(
            "insert or replace into files values(?,?,?,?)",
            (k, digest, json.dumps(meta), time.time()),
        )
        self.mark(k, "OK")
        self.count += 1
        if self.tracker:
            self.tracker.count("saved")

    def catalog(self, app, parent, ident, visited):
        if (parent, ident) in visited:
            return
        visited.add((parent, ident))
        for template, params in ROUTES.get(parent, []):
            path = template.format(id=quote(ident, safe=""))
            resource = re.sub(r"([a-z])([A-Z])", r"\1 \2", template.rsplit("/", 1)[-1])
            self.activity(f"Store data · {resource}")
            k = app + path
            try:
                pages = list(self.api.pages(path, params))
                self.save(
                    k,
                    json.dumps(pages, ensure_ascii=False).encode(),
                    kind="catalog",
                    app=app,
                    name=path.split("/")[-1],
                )
                for page in pages:
                    rows = page.get("data") if isinstance(page, dict) else None
                    for row in rows if isinstance(rows, list) else [rows]:
                        if (
                            isinstance(row, dict)
                            and row.get("type") in ROUTES
                            and row.get("id")
                        ):
                            self.catalog(app, row["type"], row["id"], visited)
            except Problem as e:
                if str(e).startswith("404"):
                    self.mark(k, "404 optional")
                    if self.tracker:
                        self.tracker.count("unavailable")
                else:
                    self.issue(k, e)

    def analytics(self, app, request_only=False, fetch_only=False):
        from sync_analytics import AnalyticsCheck, failure

        if request_only and self.read_only:
            return
        self.progress = "Analytics for " + app
        base = app + "/analytics"
        check = AnalyticsCheck(self.db, app)
        try:
            reqs = self.api.items("/v1/apps/" + app + "/analyticsReportRequests")
        except Problem as e:
            self.issue(base, e)
            check.list_failed(e)
            return
        check.clear(base)
        if self.read_only and not reqs:
            self.mark(base, "No analytics requests visible")
            print(
                " ",
                app,
                "has no visible analytics requests. Read-only mode cannot create them.",
            )
        for mode in (
            () if (fetch_only or self.read_only) else ("ONGOING", "ONE_TIME_SNAPSHOT")
        ):
            key = base + "/" + mode
            active = [
                r
                for r in reqs
                if r["attributes"]["accessType"] == mode
                and not r["attributes"].get("stoppedDueToInactivity")
            ]
            if mode == "ONGOING" and active:
                continue
            if mode == "ONE_TIME_SNAPSHOT" and self.recent(key, 31):
                continue
            payload = {
                "data": {
                    "type": "analyticsReportRequests",
                    "attributes": {"accessType": mode},
                    "relationships": {"app": {"data": {"type": "apps", "id": app}}},
                }
            }
            try:
                r = self.api.call("/v1/analyticsReportRequests", data=payload)["data"]
                if r["id"] not in {q["id"] for q in reqs}:
                    reqs.append(r)
                self.mark(key, "OK")
                check.submitted(mode, r["id"])
                print("  Requested", mode, "for", app, "• run again in 24–48 hours")
            except Problem as e:
                self.issue(key, e)
                check.rejected(mode, e)
        check.start(reqs)
        if request_only:
            return
        for req in reqs:
            mode = req["attributes"]["accessType"]
            rid = req["id"]
            key = base + "/" + rid
            try:
                reports = self.api.items(
                    "/v1/analyticsReportRequests/" + rid + "/reports"
                )
            except Problem as e:
                self.issue(key, e)
                check.record(req, failure(e))
                continue
            found = 0
            failures = set()
            empty = False
            print(f"  {mode} | {len(reports)} report types for {app}", flush=True)
            for report_num, report in enumerate(reports, start=1):
                name = report["attributes"]["name"]
                label = f"Analytics {report_num}/{len(reports)} | {name} | {mode}"
                self.activity(label)
                tag = key + "/" + report["id"]
                try:
                    instances = self.api.items(
                        "/v1/analyticsReports/" + report["id"] + "/instances"
                    )
                except Problem as e:
                    self.issue(tag, e)
                    failures.add(failure(e))
                    continue
                check.clear(tag)
                for inst_num, inst in enumerate(instances, start=1):
                    self.activity(f"{label} | instance {inst_num}/{len(instances)}")
                    iid = inst["id"]
                    group = tag + "/" + iid
                    if self.recent(group, 2) and self.group_present(group):
                        found += 1
                        if self.tracker:
                            self.tracker.count("cached")
                        continue
                    try:
                        segments = self.api.items(
                            "/v1/analyticsReportInstances/" + iid + "/segments"
                        )
                    except Problem as e:
                        self.issue(group, e)
                        failures.add(failure(e))
                        continue
                    if not segments:
                        empty = True
                        check.clear(group)
                        continue
                    ok = True
                    for seg_num, seg in enumerate(segments, start=1):
                        self.activity(
                            f"{label} | instance {inst_num}/{len(instances)} | segment {seg_num}/{len(segments)}"
                        )
                        a = seg["attributes"]
                        k = group + "/" + seg["id"] + "/" + str(a.get("checksum", ""))
                        if self.exists(k):
                            found += 1
                            if self.tracker:
                                self.tracker.count("cached")
                            continue
                        try:
                            blob = self.api.call(a["url"], download=True)
                            if a.get("sizeInBytes") and len(blob) != int(
                                a["sizeInBytes"]
                            ):
                                raise Problem("Segment size mismatch")
                            self.save(
                                k,
                                blob,
                                kind="analytics",
                                app=app,
                                name=name,
                                mode=mode,
                                instance=iid,
                                category=report["attributes"].get("category"),
                                **inst["attributes"],
                            )
                            found += 1
                        except Problem as e:
                            ok = False
                            failures.add(failure(e))
                            self.issue(k, e)
                    self.mark(group, "OK" if ok else "incomplete")
            if found:
                check.record(req, "partial" if failures or empty else "ready")
                self.mark(key, "OK")
            elif failures or req["attributes"].get("stoppedDueToInactivity"):
                check.record(req, "blocked" if "blocked" in failures else "error")
                check.clear(key)
            else:
                check.record(req, "waiting")
                self.mark(key, "pending or unavailable")
                print(
                    " ",
                    app,
                    mode,
                    "has no downloadable segments yet. Check again in 24–48 hours.",
                )

    def reports(self, vendor, kind, entries):
        last = None
        blocked = set()
        today_pt = today()
        freshness_cutoff = (today_pt - 65 * DAY).isoformat()
        consecutive_errors = 0
        entries = list(entries)
        started = self.count
        last_print = 0
        for index, q in enumerate(entries):
            group = "/".join(v for k, v in q.items() if k != "reportDate")
            date = q["reportDate"]
            k = f"{kind}/{vendor}/{group}/{date}"
            self.progress = f"{kind} {index + 1}/{len(entries)} | {group} | {date}"
            if last != group or time.monotonic() - last_print >= 5:
                print(
                    f"  {self.progress} | {self.count - started} saved in batch",
                    flush=True,
                )
                last_print = time.monotonic()
            if last != group:
                last = group
            if group in blocked:
                if self.tracker:
                    self.tracker.count("skipped")
                    self.tracker.count("done")
                continue
            old = date < freshness_cutoff[: len(date)]
            if self.exists(k) and (self.recent(k, 60 if old else 2)):
                if self.tracker:
                    self.tracker.count("cached")
                    self.tracker.count("done")
                continue
            prev = self.db.execute(
                "select state,seen from status where k=?", (k,)
            ).fetchone()
            if prev and (
                prev[0].startswith("410 ")
                or (
                    prev[0] == "404 unavailable"
                    and time.time() - prev[1] < (60 if old else 1) * 86400
                )
            ):
                if self.tracker:
                    self.tracker.count("skipped")
                    self.tracker.count("done")
                continue
            if self.tracker:
                label = q["reportType"].replace("_", " ").title()
                frequency = q.get("frequency", "MONTHLY").lower()
                self.tracker.activity(f"{label} · {frequency} · {date}")
            params = {
                "filter[" + a + "]": b for a, b in dict(q, vendorNumber=vendor).items()
            }
            path = "/v1/salesReports" if kind == "sales" else "/v1/financeReports"
            try:
                try:
                    blob = self.api.call(path, params)
                except Problem as exc:
                    if (
                        not str(exc).startswith("400")
                        or kind != "sales"
                        or len(date) == 10
                    ):
                        raise
                    params["filter[reportDate]"] = date + (
                        "-01-01" if len(date) == 4 else "-01"
                    )
                    blob = self.api.call(path, params)
                self.save(k, blob, kind=kind, vendor=vendor, name=q["reportType"], **q)
                consecutive_errors = 0
            except Problem as e:
                code = str(e).split(" ", 1)[0]
                transient = code.startswith("5") or code == "ProtocolError"
                consecutive_errors = consecutive_errors + 1 if transient else 0
                if code == "410":
                    self.mark(k, "410 expired")
                    if self.tracker:
                        self.tracker.count("expired")
                elif code == "404":
                    self.mark(k, "404 unavailable")
                    if self.tracker:
                        self.tracker.count("unavailable")
                else:
                    self.issue(k, e)
                    if code == "403":
                        blocked.add(group)
                        self.issue(
                            f"{kind}/{vendor}/{group}",
                            "Remaining dates skipped after 403. Verify reporting access.",
                        )
                    if code in ("429", "ConnectionError", "ReadTimeout"):
                        raise Pause(
                            "Sync interrupted. Run Sync again to retry uncollected dates."
                        )
                    if consecutive_errors >= 8:
                        raise Pause(
                            "Repeated Apple server errors. Run Sync later to retry missing dates."
                        )
            if self.tracker:
                self.tracker.count("done")
        # Clear a stale v0.1 group warning only after processing all its dates.
        for group in {
            "/".join(v for k, v in q.items() if k != "reportDate") for q in entries
        } - blocked:
            self.db.execute(
                "delete from status where k=? and state like 'Remaining dates skipped%'",
                (f"{kind}/{vendor}/{group}",),
            )
        self.db.commit()
        print(
            f"  {kind} batch finished | {len(entries)} dates considered | {self.count - started} saved"
        )
        return True

    def cached_apps(self):
        row = self.db.execute(
            "select digest from files where k='apps' order by seen desc limit 1"
        ).fetchone()
        if not row:
            return []
        path = self.root / "Raw" / row[0][:2] / row[0]
        try:
            return [
                item for page in json.loads(path.read_bytes()) for item in page["data"]
            ]
        except (OSError, ValueError, KeyError, TypeError):
            return []

    def each_app(self, apps, phase, detail):
        if self.tracker:
            self.tracker.begin(phase, detail)
        for app in apps:
            if self.tracker:
                self.tracker.activity(detail, app)
            yield app
            if self.tracker:
                self.tracker.count("done")

    def run(self, vendors):
        self.progress = "Fetching app list"
        if self.tracker:
            self.tracker.activity(self.progress)
        print(
            "Mode:",
            "Analytics" if self.analytics_only else "Quick" if self.quick else "Full",
            "|",
            "Read-only" if self.read_only else "Analytics requests enabled",
        )
        team = self.api.c["issuer"]
        self.db.execute("create table if not exists team(issuer text)")
        previous = self.db.execute("select issuer from team").fetchone()
        if previous and previous[0] != team:
            raise SystemExit(
                "Different team detected. Move the previous AppHarvest Data folder before switching teams."
            )
        cached = False
        try:
            apps = self.api.items("/v1/apps")
        except Problem as e:
            if not self.read_only or not str(e).startswith("403"):
                raise
            cached = True
            apps = self.cached_apps() if previous else []
            if apps and self.tracker:
                self.tracker.count("cached")
            self.issue(
                "apps",
                "403 App list unavailable. Using cached apps for analytics, and vendor reports.",
            )
        if not apps and not self.read_only:
            raise Problem("No visible apps. Verify the team and key permissions.")
        if not apps and not cached:
            self.issue("apps", "No visible apps. Continuing with vendor reports.")
        if not previous:
            self.db.execute("insert into team values(?)", (team,))
            self.db.commit()
        if not cached and apps:
            self.save(
                "apps",
                json.dumps([{"data": apps}]).encode(),
                kind="catalog",
                app="",
                name="apps",
            )
        print("Found", len(apps), "apps.")
        if self.tracker:
            self.tracker.totals(
                app_order=[str(app["id"]) for app in apps],
                requests=len(apps),
                analytics=len(apps),
                catalogue=len(apps),
            )
        if not self.analytics_only:
            d = today()
            jobs = list(plan(d))
            sales = [q for q in jobs if q["reportType"] == "SALES"]
            specialist = [q for q in jobs if q["reportType"] != "SALES"]
            finance = [
                {"reportType": t, "regionCode": r, "reportDate": m}
                for t, r in [("FINANCIAL", "ZZ"), ("FINANCE_DETAIL", "Z1")]
                for m in reversed(list(months(d, 13 if self.quick else 121)))
            ]
            if self.tracker:
                self.tracker.totals(
                    sales=len(sales) * len(vendors),
                    finance=len(finance) * len(vendors),
                    specialist=len(specialist) * len(vendors),
                )
            if not self.read_only:
                for app in self.each_app(
                    apps, "requests", "Checking analytics requests"
                ):
                    print("Analytics:", app["attributes"].get("name"), app["id"])
                    self.analytics(app["id"], request_only=True)
            if self.tracker:
                self.tracker.begin("sales", "Checking sales history")
            for vendor in vendors:
                if not self.reports(vendor, "sales", sales):
                    return
        for app in self.each_app(apps, "analytics", "Checking available analytics"):
            print("Downloading analytics:", app["attributes"].get("name"))
            self.analytics(app["id"], fetch_only=True)
        if self.analytics_only:
            print("Analytics check complete.")
            return
        if self.tracker:
            self.tracker.begin("finance", "Checking finance periods")
        for vendor in vendors:
            if not self.reports(vendor, "finance", finance):
                return
        if self.quick:
            print(
                "Quick sync complete. Full sync also checks the catalogue, older finance and specialist reports."
            )
            return
        for app in self.each_app(apps, "catalogue", "Checking store data"):
            print("Store, reviews, builds and pricing:", app["attributes"].get("name"))
            self.catalog(app["id"], "apps", app["id"], set())
        if self.tracker:
            self.tracker.begin("specialist", "Checking specialist sales reports")
        for vendor in vendors:
            if not self.reports(vendor, "sales", specialist):
                return


def collect(mode, read_only, tracker):
    result, note = "finished", ""
    if mode == "export":
        job = Archive(ROOT, None, tracker=tracker)
    else:
        c, key = setup()
        api = Apple(c, key, read_only=read_only, tracker=tracker)
        job = Archive(
            ROOT,
            api,
            read_only=read_only,
            quick=mode == "quick",
            analytics_only=mode == "analytics",
            tracker=tracker,
        )
        stop = threading.Event()
        threading.Thread(target=job.watch, args=(stop,), daemon=True).start()
        try:
            job.run(c["vendors"])
            job.db.execute("delete from status where k='sync/analytics'")
            if mode != "analytics":
                job.db.execute("delete from status where k='sync'")
            job.db.commit()
        except (Pause, Problem) as e:
            note = warning_summary(e)
            print("Sync incomplete:", note, flush=True)
            job.issue("sync/analytics" if mode == "analytics" else "sync", e)
            result = "incomplete"
        except KeyboardInterrupt:
            result = "stopped"
            note = "Stopped by request. Exported the data collected so far."
            print("Stopped. Exporting files collected so far.")
        finally:
            stop.set()
        tracker.begin(
            "export",
            "Building the local database and share files",
            previous="done" if result == "finished" else result,
            note="Stopped by request. Saving collected data."
            if result == "stopped"
            else note,
        )
    print("Building local database and upload files...")
    export(ROOT, job.db, progress=tracker.activity)
    print("Saved", job.count, "files this run.", len(job.issues), "warnings this run.")
    print("Review", ROOT / "Status.csv", "for coverage and any gaps.")
    print("Share only selected files from", ROOT / "Share")
    return result, note


def main():
    os.umask(0o077)
    BASE.mkdir(parents=True, exist_ok=True)
    with (BASE / "lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit("Another sync is running.") from None
        if "--export" in sys.argv:
            mode = "export"
        elif "--analytics-only" in sys.argv:
            mode = "analytics"
        else:
            mode = "quick" if "--quick" in sys.argv else "full"
        read_only = (
            "--read-only" in sys.argv
            or "--allow-analytics-requests" not in sys.argv
            or mode in ("analytics", "export")
        )
        tracker = SyncProgress(BASE, mode, read_only)
        try:
            result, note = collect(mode, read_only, tracker)
        except KeyboardInterrupt:
            tracker.finish("stopped", "The run stopped before export finished.")
            raise
        except BaseException as exc:
            if isinstance(exc, SystemExit):
                note = "Check your team, key and Keychain access, then try again."
            elif tracker.data["phase"] == "export":
                note = "Export failed. Check disk space and try Rebuild exports."
            else:
                note = "The sync failed. Check the Sync centre before retrying."
            tracker.finish("failed", note)
            raise
        tracker.finish(result, note, exported=True)


if __name__ == "__main__":
    main()
