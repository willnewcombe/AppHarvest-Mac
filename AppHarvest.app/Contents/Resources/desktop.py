"""Local view model. Newline JSON on a private pipe, no listening socket."""

import csv
import datetime as dt
import fcntl
import functools
import json
import os
import re
import signal
import sqlite3
import subprocess
import sys
import threading
import time
from collections import Counter, deque
from decimal import Decimal, InvalidOperation
from pathlib import Path

import agent_setup
from export import rows
from harvest import BASE, ROOT
from insights import read_report
from sync_analytics import analytics_status
from sync_issues import issue_summary
from sync_progress import read_last_sync, read_progress
from updater import Updater

os.umask(0o077)
NEW = {"1", "1E", "1EP", "1EU", "1F", "1T", "F1"}
OUT = (
    "Start-here.txt",
    "Apps.csv",
    "Sales.csv",
    "Finance.csv",
    "Analytics.csv",
    "Coverage.csv",
    "Reviews.csv",
    "Releases.csv",
)


def raw(digest):
    if not re.fullmatch("[0-9a-f]{64}", digest):
        raise ValueError()
    return (ROOT / "Raw" / digest[:2] / digest).read_bytes()


def recent_files(con):
    return con.execute("""select k,digest,seen from (select k,digest,seen,row_number() over
      (partition by k order by seen desc) as n from files where k='apps' or k glob 'sales/*/SALES/SUMMARY/1_0/DAILY/*') where n=1 order by k""").fetchall()


@functools.lru_cache(800)
def day_data(digest):
    out = Counter()
    for row in rows(raw(digest)):
        try:
            prod = row.get("Apple Identifier", "")
            parent = row.get("Parent Identifier", "")
            code = row.get("Product Type Identifier", "")
            unit = int(row["Units"])
            proceeds = Decimal(
                row.get(
                    "Developer Proceeds", row.get("Developer Proceeds (per unit)", "0")
                )
                or "0"
            )
            if not proceeds.is_finite():
                raise ValueError()
            curr = row.get("Currency of Proceeds", "").strip().upper()
            if not re.fullmatch("[A-Z]{3}", curr):
                curr = "UNK"
            if unit and proceeds:
                out[(prod, parent, curr)] += unit * proceeds
            if unit > 0 and code in NEW:
                out[(prod, parent, "units")] += unit
        except (InvalidOperation, KeyError, ValueError):
            out[("", "", "invalid")] += 1
    return out


def portfolio(files):
    apps = {}
    skus = {}
    data = {}
    notes = 0
    sellers = {}
    for k, d, _ in files:
        if k == "apps":
            for page in json.loads(raw(d)):
                for item in page["data"]:
                    attrs = item["attributes"]
                    apps[item["id"]] = dict(
                        name=attrs.get("name", item["id"]),
                        bundle=attrs.get("bundleId", ""),
                        locale=attrs.get("primaryLocale", ""),
                    )
                    if attrs.get("sku"):
                        sku = attrs["sku"]
                        skus[sku] = item["id"] if sku not in skus else "other"
    for k, d, _ in files:
        if k == "apps":
            continue
        date = k.rsplit("/", 1)[1]
        try:
            dt.date.fromisoformat(date)
            items = day_data(d)
        except (OSError, EOFError, ValueError, csv.Error):
            notes += 1
            continue
        sellers.setdefault(date, set()).add(k.split("/")[1])
        bucket = data.setdefault(date, {})
        for (prod, parent, metric), amount in items.items():
            if metric == "invalid":
                notes += int(amount)
                continue
            code = prod if prod in apps else skus.get(parent, "other")
            m = bucket.setdefault(code, {})
            m[metric] = m.get(metric, 0) + float(amount)
    observed = set().union(*sellers.values())
    try:
        observed.update(json.loads((BASE / "account.json").read_text())["vendors"])
    except (OSError, KeyError, ValueError):
        pass
    return dict(
        apps=apps,
        days=data,
        skipped=notes,
        incompleteDays=[d for d, v in sellers.items() if v != observed],
    )


def locked():
    with (BASE / "lock").open("a") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
    return False


def display_records(records):
    # Details stay on disk. Strip signed links from the UI.
    return [
        (
            key,
            re.sub(r"https?://\S+", "[address removed]", value, flags=re.I)[:300],
            seen,
        )
        for key, value, seen in records
    ]


def status_view(con):
    current = con.execute(
        "select k,state,seen from status order by seen desc limit 80"
    ).fetchall()
    issues = con.execute("""select k,state,seen from status where state not in ('OK','pending or unavailable')
       and state not like '410 %' and state not like '404 %' order by seen desc""").fetchall()
    counts = dict(
        con.execute("""select case when k like 'sales/%' then 'sales' when k like 'finance/%' then 'finance'
       when k like '%/analytics/%' then 'analytics' else 'catalog' end,count(distinct k) from files group by 1""")
    )
    other = dict(
        con.execute("""select case when state like '410 %' then 'expired' when state like '404 %' then 'unavailable'
       when state='pending or unavailable' then 'pending' else 'other' end,count(*) from status group by 1""")
    )
    byapp = dict(
        con.execute(
            "select substr(k,1,instr(k,'/')-1),count(distinct k) from files where k like '%/analytics/%' group by 1"
        )
    )
    analytics = analytics_status(con)
    flags = issue_summary(con, ROOT, issues=issues)
    other["pending"] = analytics["counts"].get("waiting", 0)
    return dict(
        analytics=analytics,
        flags=flags,
        recent=display_records(current),
        issues=display_records(issues[:120]),
        warnings=len(issues),
        counts=counts,
        byapp=byapp,
        **other,
    )


def credentials():
    try:
        account = json.loads((BASE / "account.json").read_text())
        return str(account["key"])[-4:]
    except (OSError, ValueError, KeyError):
        return ""


def configure(item):
    import jwt
    from keyring.backends.macOS import Keyring

    issuer = item["issuer"].strip()
    kid = item["kid"].strip()
    vendors = [v.strip() for v in item["vendors"].split(",")]
    if not (
        re.fullmatch("[a-fA-F0-9-]{36}", issuer)
        and re.fullmatch("[A-Za-z0-9]{5,32}", kid)
        and all(re.fullmatch("[a-zA-Z0-9-]{1,40}", v) for v in vendors)
    ):
        return "Check the issuer ID, key ID and vendor numbers."
    with (BASE / "lock").open("a") as guard:
        try:
            fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return "Wait for the current sync to finish."
        if (ROOT / "Index.sqlite").is_file():
            with sqlite3.connect(
                (ROOT / "Index.sqlite").as_uri() + "?mode=ro", uri=True
            ) as c:
                if c.execute(
                    "select 1 from sqlite_master where name='team'"
                ).fetchone():
                    prev = c.execute("select issuer from team limit 1").fetchone()
                    if prev and prev[0].lower() != issuer.lower():
                        return "The local archive belongs to another Apple team."
                    if prev:
                        issuer = prev[0]
        result = subprocess.run(
            [
                "/usr/bin/osascript",
                "-e",
                "activate",
                "-e",
                'POSIX path of (choose file with prompt "Select the App Store Connect .p8 private key")',
            ],
            capture_output=True,
            text=True,
        )
        if result.returncode:
            return "Key selection cancelled."
        path = Path(result.stdout.rstrip("\n"))
        if path.suffix.lower() != ".p8" or path.stat().st_size > 16384:
            return "Choose your original .p8 file."
        key = path.read_text().strip()
        jwt.encode({"iss": issuer}, key, algorithm="ES256")
        Keyring().set_password("AppHarvest", kid, key)
        f = BASE / "account.new"
        f.write_text(
            json.dumps(
                dict(issuer=issuer, key=kid, vendors=list(dict.fromkeys(vendors)))
            )
        )
        f.replace(BASE / "account.json")
    return "Key saved in Keychain."


def open_file(name):
    candidates = {f: ROOT / "Share" / f for f in OUT}
    candidates.update(
        {
            "archive": ROOT,
            "share": ROOT / "Share",
            "status": ROOT / "Status.csv",
            "database": ROOT / "Portfolio.duckdb",
            "errors": ROOT / "Import-errors.csv",
        }
    )
    if name == "apple":
        subprocess.Popen(
            [
                "/usr/bin/open",
                "https://appstoreconnect.apple.com/access/integrations/api",
            ],
            stdout=subprocess.DEVNULL,
        )
        return
    path = candidates[name]
    if not path.exists():
        raise FileNotFoundError()
    subprocess.Popen(
        ["/usr/bin/open"] + (["-R"] if path.is_file() else []) + [str(path)],
        stdout=subprocess.DEVNULL,
    )


class Monitor:
    def __init__(self):
        self.updates = Updater(BASE)
        self.relaunch = False
        self.p = None
        self.logs = deque(maxlen=120)
        self.stage = ""
        self.result = ""
        self.last = None
        self.stopping = False
        self.run_mode = ""
        self.start = 0
        self.paused = False

    def log(self, p):
        for line in p.stdout:
            line = line.strip()
            if not line:
                continue
            line = re.sub(r"https?://\S+", "[address removed]", line)
            line = re.sub(r"\b\d{8}\b", "••••", line)
            self.logs.append((time.time(), line[:320]))
            if "Building local database" in line:
                self.stage = "Exporting"
            if "Check: sync " in line or line.startswith("Sync incomplete:"):
                self.paused = True
            if "Another sync is running" in line:
                self.paused = True
        p.stdout.close()
        rc = p.wait()
        self.result = (
            "Failed"
            if rc
            else "Stopped"
            if self.stopping
            else "Incomplete"
            if self.paused
            else "Finished"
        )
        self.stage = ""
        self.p = None

    def launch(self, mode, readonly):
        if self.p or locked():
            return "A sync is already running."
        if mode not in ("full", "quick", "analytics", "export"):
            return "Unknown action."
        if mode != "export" and not credentials():
            return "Add your team key in Settings first."
        args = [sys.executable, "-B", "-u", str(Path(__file__).with_name("harvest.py"))]
        if mode != "full":
            args += ["--analytics-only" if mode == "analytics" else "--" + mode]
        if readonly or mode == "analytics":
            args += ["--read-only"]
        elif mode in ("full", "quick"):
            args += ["--allow-analytics-requests"]
        p = subprocess.Popen(
            args,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
            start_new_session=True,
        )
        self.p = p
        self.stage = "Exporting" if mode == "export" else "Syncing"
        self.run_mode = mode
        self.start = time.time()
        self.stopping = self.paused = False
        self.result = ""
        self.logs.clear()
        threading.Thread(target=self.log, args=(p,), daemon=False).start()
        return ""

    def snapshot(self, force=False):
        p = self.p
        busy = bool(p or locked())
        run = read_progress(BASE, busy, getattr(p, "pid", None))
        if (
            not busy
            and run
            and self.start
            and run["started"] < self.start - 1
            and self.result in ("Failed", "Stopped")
        ):
            run = None
        last_sync = read_last_sync(BASE) if not run or run["mode"] == "export" else None
        info = dict(
            run=run,
            lastSync=last_sync,
            analytics={"rows": [], "counts": {}, "legacy": 0},
            flags={"groups": [], "importErrors": 0},
            mcp=agent_setup.status(BASE),
            update=self.updates.snapshot(),
            busy=busy,
            owned=bool(p),
            stage=self.stage,
            result=self.result,
            logs=list(self.logs),
            start=self.start,
            mode=self.run_mode,
            stopping=self.stopping,
            key=credentials(),
            files={},
            recent=[],
            issues=[],
            warnings=0,
            counts={},
            byapp={},
            pending=0,
            expired=0,
            unavailable=0,
        )
        for name in OUT + ("Portfolio.duckdb", "Status.csv", "Import-errors.csv"):
            path = (ROOT / "Share" / name) if name in OUT else ROOT / name
            if path.exists():
                info["files"][name] = [path.stat().st_size, path.stat().st_mtime]
        db = ROOT / "Index.sqlite"
        files = []
        if db.exists():
            con = sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=1.5)
            try:
                # Keep related counts and rows on the same revision while the collector writes.
                con.execute("BEGIN")
                info.update(status_view(con))
                files = recent_files(con)
            finally:
                con.close()
        if files != self.last or force:
            info.update(portfolio(files))
            self.last = files
        return info

    def handle(self, cmd):
        action = cmd.get("action")
        if action == "insight":
            result = read_report(ROOT / "Portfolio.duckdb", cmd)
            return {"insight": result, "request": cmd.get("request")}
        if action == "brief":
            content = cmd.get("content")
            if not isinstance(content, str) or not 1 <= len(content) <= 12000:
                return {"notice": "Brief too large to save."}
            dest = ROOT / "Share"
            dest.mkdir(parents=True, exist_ok=True)
            name = (
                "Portfolio-review-"
                + dt.datetime.now().strftime("%Y%m%d-%H%M%S")
                + ".md"
            )
            with (dest / name).open("x", encoding="utf-8") as f:
                f.write(content)
            open_file("share")
            return {"notice": "Review saved in your Share folder."}

        msg = ""
        if action == "mcpToggle":
            msg = agent_setup.toggle(BASE, cmd.get("enabled"))
        elif action == "mcpCopy":
            msg = agent_setup.copy_setup(BASE, cmd.get("kind"))
        elif action == "updateCheck":
            self.updates.check()
        elif action == "updateRestart":
            if self.p or locked():
                return {"notice": "Wait for the sync to finish before restarting."}
            if self.updates.snapshot()["state"] != "ready":
                return {"notice": "No update is ready yet."}
            self.relaunch = True
            return {"quitForUpdate": True}
        elif action == "updateAuto":
            self.updates.toggle(cmd.get("enabled"))
        elif action == "setup":
            msg = configure(cmd)
        elif action == "show":
            open_file(cmd.get("file"))
        elif action == "run":
            msg = self.launch(cmd.get("mode"), cmd.get("readOnly") is not False)
        elif action == "stop":
            if self.p and not self.stopping and self.stage == "Syncing":
                self.stopping = True
                self.p.send_signal(signal.SIGINT)
        result = self.snapshot(action == "init")
        if msg:
            result["notice"] = msg
        return result


def main():
    BASE.mkdir(exist_ok=True, parents=True)
    host = os.getppid()
    monitor = Monitor()
    monitor.updates.check(automatic=True)
    for line in sys.stdin:
        try:
            cmd = json.loads(line)
            answer = monitor.handle(cmd)
        except sqlite3.OperationalError:
            answer = {"notice": "Waiting for the local archive. Retrying shortly."}
        except Exception as error:
            answer = {
                "notice": "Could not complete that action ("
                + type(error).__name__
                + "). Check your local archive and Keychain access."
            }
        try:
            print(json.dumps(answer, ensure_ascii=True, allow_nan=False), flush=True)
        except BrokenPipeError:
            break

    monitor.updates.close(monitor.p)
    if monitor.relaunch:
        # LaunchServices may otherwise route the open command to the exiting host.
        for _ in range(100):
            if os.getppid() != host:
                subprocess.run(
                    ["/usr/bin/open", str(monitor.updates.app)],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    check=False,
                )
                break
            time.sleep(0.05)


if __name__ == "__main__":
    main()
