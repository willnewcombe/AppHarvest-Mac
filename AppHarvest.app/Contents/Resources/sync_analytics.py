"""Analytics availability by app and request type, independent of archived history."""

import json
import time
from collections import Counter, defaultdict

MODES = ("ONGOING", "ONE_TIME_SNAPSHOT")
PENDING = "pending or unavailable"
DETAILS = {
    "ready": "Files are available in the local archive.",
    "partial": "Some files are available. Retry the missing files with Check analytics.",
    "waiting": "No files were available. Apple may still be preparing them, or there may be no eligible data.",
    "blocked": "Access refused. Retry with Check analytics and review your team key permissions.",
    "error": "Could not check or download files. Retry with Check analytics.",
    "missing": "No request visible. Read-only sync cannot create one.",
    "stopped": "Apple stopped this request for inactivity. A new request is needed.",
    "unknown": "Use Check analytics to refresh this older status.",
}
REQUESTED = "Request submitted. Use Check analytics in 24–48 hours."


def failure(error):
    return "blocked" if str(error).split(" ", 1)[0] in {"401", "403"} else "error"


def _aggregate(states):
    if "partial" in states or ("ready" in states and len(set(states)) > 1):
        return "partial"
    for state in ("blocked", "error", "waiting", "ready", "stopped"):
        if state in states:
            return state
    return "missing"


class AnalyticsCheck:
    """Record each POST immediately and aggregate the GETs without relying on API order."""

    def __init__(self, db, app):
        self.db = db
        self.app = app
        self.base = app + "/analytics"
        self.results = defaultdict(dict)
        self.db.execute(
            """create table if not exists analytics_sync(
                app text, mode text, rid text, requested real, checked real,
                state text, detail text, primary key(app, mode))"""
        )
        self.created = {
            mode: (rid, requested)
            for mode, rid, requested in self.db.execute(
                "select mode,rid,requested from analytics_sync where app=?", (app,)
            )
        }
        self.failures = {}
        for mode in MODES:
            # Preserve the POST timestamp from old status tables. Never change the
            # date used by the collector to enforce the snapshot request interval.
            row = db.execute(
                "select state,seen from status where k=?", (self.base + "/" + mode,)
            ).fetchone()
            if row:
                if row[0] == "OK":
                    if row[1] > self.created.get(mode, ("", 0))[1]:
                        self.created[mode] = ("", row[1])
                else:
                    self.failures[mode] = failure(row[0])

    def _store(self, mode, state, detail=""):
        rid, requested = self.created.get(mode, ("", 0))
        self.db.execute(
            "insert or replace into analytics_sync values(?,?,?,?,?,?,?)",
            (
                self.app,
                mode,
                rid,
                requested,
                time.time(),
                state,
                detail or DETAILS[state],
            ),
        )
        self.db.commit()

    def list_failed(self, error):
        for mode in MODES:
            self._store(mode, failure(error))

    def clear(self, key):
        """Clear a transient status if this exact operation subsequently worked."""
        if self.db.execute(
            "select 1 from status where k=? and state!='OK'", (key,)
        ).fetchone():
            self.db.execute("delete from status where k=?", (key,))
            self.db.commit()

    def submitted(self, mode, rid):
        stamp = self.db.execute(
            "select seen from status where k=?", (self.base + "/" + mode,)
        ).fetchone()[0]
        self.created[mode] = (rid, stamp)
        self.failures.pop(mode, None)
        self._store(mode, "waiting", REQUESTED)

    def rejected(self, mode, error):
        self.failures[mode] = failure(error)
        self._store(mode, self.failures[mode], self._rejection(mode))

    def _rejection(self, mode):
        if self.failures[mode] == "blocked":
            return "Apple denied the new request. Check your team key permissions."
        return "Could not create a new request. Review the last error before retrying."

    def start(self, requests):
        # As soon as a mode finishes, the UI can show it while the other mode downloads.
        self.remaining = defaultdict(set)
        for req in requests:
            self.remaining[req["attributes"]["accessType"]].add(req["id"])
        # Store the ID-to-mode mapping before downloading. Otherwise the legacy
        # reader can count an old pending ID twice while the second mode is in flight.
        self.db.execute(
            """create table if not exists analytics_modes(
               app text, rid text, mode text, primary key(app,rid))"""
        )
        self.db.executemany(
            "insert or replace into analytics_modes values(?,?,?)",
            (
                (self.app, rid, mode)
                for mode, ids in self.remaining.items()
                if mode in MODES
                for rid in ids
            ),
        )
        self.db.commit()
        for mode in MODES:
            if not self.remaining[mode]:
                self._summarise(mode)

    def record(self, request, state):
        attrs = request["attributes"]
        mode = attrs["accessType"]
        if attrs.get("stoppedDueToInactivity"):
            state = "stopped"
        self.results[mode][request["id"]] = state
        self.remaining[mode].discard(request["id"])
        if mode in MODES and not self.remaining[mode]:
            self._summarise(mode)

    def _summarise(self, mode):
        results = self.results[mode]
        active = {k: v for k, v in results.items() if v != "stopped"}
        rid, requested = self.created.get(mode, ("", 0))
        if mode in self.failures:
            if mode == "ONGOING" and active:
                # Someone else may have created the ongoing request in the meantime.
                self.clear(self.base + "/" + mode)
            else:
                self._store(mode, self.failures[mode], self._rejection(mode))
                return
        if rid and rid in results:
            # Old snapshots can still list files when the new one has none.
            state = results[rid]
            if state == "stopped" and active:
                state = _aggregate(active.values())
            self._store(mode, state)
        elif requested and time.time() - requested < 2 * 86400 and (rid or not results):
            self._store(mode, "waiting", REQUESTED)
        elif rid and active and mode == "ONE_TIME_SNAPSHOT":
            self._store(
                mode,
                "unknown",
                "The last submitted request is no longer visible. Use Check analytics to refresh.",
            )
        else:
            self._store(mode, _aggregate(active.values() or results.values()))


def _archived(db):
    """Read one metadata value per request, even with many daily segment files."""
    modes = {}
    totals = Counter()
    for app, rid, meta, n in db.execute(
        """with paths as (
               select substr(k,1,instr(k,'/')-1) app,
                      substr(k,instr(k,'/analytics/')+11) rest, k
               from files where k glob '*/analytics/*'
           ), requests as (
               select app,substr(rest,1,instr(rest,'/')-1) rid, min(k) example,
                      count(distinct k) n
               from paths group by app,rid
           )
           select app,rid,(select meta from files where k=example limit 1),n
           from requests"""
    ):
        try:
            mode = json.loads(meta).get("mode")
        except (ValueError, TypeError, AttributeError):
            continue
        if mode in MODES:
            modes[app, rid] = mode
            totals[app, mode] += n
    return modes, totals


def _legacy(db, current, modes):
    # Older archives record submissions by mode and download checks by ID.
    # An unknown ID cannot safely be paired with a mode based on ordering.
    by_app = defaultdict(dict)
    for key, state, seen in db.execute(
        """select k,state,seen from status
           where k glob '*/analytics' or (k glob '*/analytics/*' and k not glob '*/analytics/*/*')"""
    ):
        app, _, suffix = key.partition("/analytics")
        by_app[app][suffix.lstrip("/")] = (state, seen)

    for app, checks in by_app.items():
        if all((app, mode) in current for mode in MODES):
            continue
        requests = {k: v for k, v in checks.items() if k and k not in MODES}
        root = checks.get("")
        if root and root[1] >= max((v[1] for k, v in checks.items() if k), default=0):
            state = (
                "missing"
                if root[0] == "No analytics requests visible"
                else failure(root[0])
            )
            yield app, "UNKNOWN", state, 0, root[1], DETAILS[state]
            continue

        known = defaultdict(list)
        for rid, (raw, seen) in requests.items():
            mode = modes.get((app, rid), "UNKNOWN")
            state = (
                "waiting"
                if raw == PENDING
                else "ready"
                if raw == "OK"
                else failure(raw)
            )
            if mode == "UNKNOWN":
                if state == "ready":
                    state = "unknown"
                yield app, mode, state, 0, seen, DETAILS[state]
            else:
                known[mode].append((state, seen))
        for mode in MODES:
            if (app, mode) in current:
                continue
            posted, stamp = checks.get(mode, ("", 0))
            if mode in known:
                state = _aggregate([s for s, _ in known[mode]])
                checked = max(t for _, t in known[mode])
                if posted == "OK" and stamp > checked:
                    state, checked = "unknown", stamp
                yield (
                    app,
                    mode,
                    state,
                    stamp if posted == "OK" else 0,
                    checked,
                    DETAILS[state],
                )
            elif posted and posted != "OK":
                state = failure(posted)
                yield app, mode, state, 0, stamp, DETAILS[state]
            elif posted and not requests:
                yield app, mode, "waiting", stamp, stamp, REQUESTED


def analytics_status(db):
    """Read-only dashboard snapshot. No request IDs, error bodies or download URLs."""
    modes, totals = _archived(db)
    if db.execute(
        "select 1 from sqlite_master where name='analytics_modes'"
    ).fetchone():
        modes.update(
            {
                (app, rid): mode
                for app, rid, mode in db.execute(
                    "select app,rid,mode from analytics_modes"
                )
            }
        )
    rows = []
    counts = dict.fromkeys(DETAILS, 0)
    current = set()

    def add(app, mode, state, requested, checked, detail):
        rows.append(
            {
                "app": app,
                "mode": mode,
                "state": state,
                "requested": requested,
                "checked": checked,
                "detail": detail,
                "files": totals[app, mode],
            }
        )
        counts[state] += 1

    if db.execute("select 1 from sqlite_master where name='analytics_sync'").fetchone():
        for item in db.execute(
            "select app,mode,state,requested,checked,detail from analytics_sync"
        ):
            add(*item)
            current.add(item[:2])
    legacy = 0
    for item in _legacy(db, current, modes):
        add(*item)
        legacy += 1
    rows.sort(key=lambda r: (r["app"], r["mode"]))
    return {"rows": rows, "counts": counts, "legacy": legacy}
