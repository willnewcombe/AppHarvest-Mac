"""Local snapshots shared by the collector and the desktop, independent of stdout."""

import json
import math
import os
import re
import tempfile
import threading
import time
from pathlib import Path

PHASES = {
    "discover": ("Discover apps", "steps"),
    "requests": ("Analytics requests", "apps"),
    "sales": ("Sales", "checks"),
    "analytics": ("App analytics", "apps"),
    "finance": ("Finance", "checks"),
    "catalogue": ("Store catalogue", "apps"),
    "specialist": ("Specialist reports", "checks"),
    "export": ("Build exports", "steps"),
}
COUNTERS = ("saved", "cached", "skipped", "issues", "expired", "unavailable")
MODES = {"full", "quick", "analytics", "export"}
RESULTS = {"running", "finished", "failed", "incomplete", "stopped"}


def _phases(mode, read_only):
    if mode != "export":
        yield "discover"
        if not read_only and mode != "analytics":
            yield "requests"
        if mode != "analytics":
            yield "sales"
        yield "analytics"
        if mode != "analytics":
            yield "finance"
        if mode == "full":
            yield "catalogue"
            yield "specialist"
    yield "export"


def _write(path, data):
    """The status display must not stop a sync on a read-only or full volume."""
    tmp = None
    try:
        with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as out:
            tmp = Path(out.name)
            json.dump(data, out, allow_nan=False)
        tmp.replace(path)
    except (OSError, ValueError, TypeError):
        if tmp:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass


def _numbers(record, keys):
    return all(
        type(record[k]) in (int, float) and math.isfinite(record[k]) and record[k] >= 0
        for k in keys
    )


def _read(path):
    try:
        if path.stat().st_size > 65536:
            return None
        data = json.loads(path.read_bytes())
        if (
            data["schema"] != 1
            or data["mode"] not in MODES
            or data["state"] not in RESULTS
            or type(data["pid"]) is not int
            or not 0 < data["pid"] < 2**31
            or type(data["readOnly"]) is not bool
            or not _numbers(
                data, ("started", "updated", "ended", "lastActivity", "saved", "issues")
            )
            or not all(
                isinstance(data[k], str) for k in ("appId", "appName", "detail", "note")
            )
        ):
            return None
        order = data.get("appOrder", [])
        if not isinstance(order, list) or not all(
            isinstance(app, str) for app in order
        ):
            return None
        ids = list(_phases(data["mode"], data["readOnly"]))
        if data["phase"] not in ids or [s["id"] for s in data["stages"]] != ids:
            return None
        for stage in data["stages"]:
            if (
                (stage["label"], stage["unit"]) != PHASES[stage["id"]]
                or stage["state"]
                not in {
                    "waiting",
                    "running",
                    "done",
                    "skipped",
                    "failed",
                    "stopped",
                    "incomplete",
                }
                or not _numbers(stage, (*COUNTERS, "done", "total", "started", "ended"))
            ):
                return None
        retry = data["retry"]
        if retry is not None and (
            not isinstance(retry["status"], str)
            or not _numbers(retry, ("attempt", "until"))
        ):
            return None
        return data
    except (OSError, ValueError, KeyError, TypeError, OverflowError, RecursionError):
        return None


def _interrupted(data):
    data.update(
        state="failed",
        ended=data["updated"],
        retry=None,
        note="The previous run ended unexpectedly. Run it again to resume.",
    )
    for stage in data["stages"]:
        if stage["state"] == "running":
            stage.update(state="failed", ended=data["updated"])
        elif stage["state"] == "waiting":
            stage["state"] = "skipped"
    return data


def read_progress(base, busy, pid=None):
    """A stale file never proves that a collector owns the archive lock."""
    data = _read(base / "SyncProgress.json")
    if not data:
        return None
    if busy:
        if data["state"] != "running" or (pid and pid != data["pid"]):
            return None
        try:
            os.kill(data["pid"], 0)
        except OSError:
            return None
    elif data["state"] == "running":
        return _interrupted(data)
    return data


def read_last_sync(base):
    data = _read(base / "LastSync.json")
    if data and data["mode"] != "export" and data["state"] != "running":
        return data
    return None


def _clean(text):
    return re.sub(
        r"https?://\S+", "[address removed]", str(text or ""), flags=re.IGNORECASE
    )[:200]


class SyncProgress:
    """Track completed work within a phase. Phase sizes are not time estimates."""

    def __init__(self, base, mode, read_only):
        self.path = base / "SyncProgress.json"
        self.last = base / "LastSync.json"
        # Called only after acquiring the archive lock. Recover a killed previous run.
        previous = read_progress(base, False)
        if previous and previous["mode"] != "export":
            _write(self.last, previous)
        self.lock = threading.RLock()
        self.dirty = False
        self.written = 0
        self.stages = {}
        read_only = read_only or mode in ("analytics", "export")
        for phase in _phases(mode, read_only):
            label, unit = PHASES[phase]
            self.stages[phase] = {
                "id": phase,
                "label": label,
                "state": "waiting",
                "unit": unit,
                "done": 0,
                "total": int(unit == "steps"),
                "started": 0,
                "ended": 0,
                **dict.fromkeys(COUNTERS, 0),
            }
        self.data = {
            "schema": 1,
            "pid": os.getpid(),
            "mode": mode,
            "readOnly": read_only,
            "state": "running",
            "started": time.time(),
            "ended": 0,
            "note": "",
            "saved": 0,
            "issues": 0,
            "stages": list(self.stages.values()),
        }
        self.current = None
        if mode == "export":
            self.begin("export", "Building the local database and share files")
        else:
            self.begin("discover", "Connecting to App Store Connect")

    def _changed(self, force=False):
        self.data["lastActivity"] = time.time()
        self.dirty = True
        self.flush(force)

    def flush(self, force=False):
        # A periodic flush from Archive.watch also publishes the last detail when a
        # slow network request starts just inside the throttle interval.
        with self.lock:
            if self.dirty and (force or time.monotonic() - self.written >= 0.5):
                self.dirty = False
                self.data["updated"] = time.time()
                _write(self.path, self.data)
                self.written = time.monotonic()

    def totals(self, *, app_order=None, **counts):
        with self.lock:
            # App identifiers are numeric in ASC. Object key order in JavaScript
            # differs from API order, so preserve the actual queue explicitly.
            if app_order and len(json.dumps(app_order)) < 48000:
                self.data["appOrder"] = app_order
            for key, value in counts.items():
                if key in self.stages:
                    self.stages[key]["total"] = value
            self._changed()

    def _end(self, result):
        if not self.current:
            return
        if result == "done":
            if self.current["unit"] == "steps":
                self.current["done"] = 1
            elif self.current["total"] == 0:
                result = "skipped"
        self.current.update(state=result, ended=time.time())

    def begin(self, phase, detail, previous="done", note=""):
        with self.lock:
            self._end(previous)
            self.current = self.stages[phase]
            # Jumping to export after an interruption leaves later work explicitly skipped.
            for stage in self.stages.values():
                if stage is self.current:
                    break
                if stage["state"] == "waiting":
                    stage["state"] = "skipped"
            self.current.update(state="running", started=time.time())
            self.data.update(
                phase=phase,
                appId="",
                appName="",
                retry=None,
                detail=_clean(detail),
                note=note,
            )
            self._changed(True)

    def activity(self, detail, app=None):
        with self.lock:
            if app:
                self.data.update(
                    appId=_clean(app["id"]),
                    appName=_clean(app["attributes"].get("name")),
                )
            self.data["detail"] = _clean(detail)
            self._changed(bool(app) or self.current["id"] == "export")

    def count(self, key):
        with self.lock:
            self.current[key] += 1
            if key in ("saved", "issues"):
                self.data[key] += 1
            self._changed()

    def retry(self, status=None, attempt=0, delay=0):
        with self.lock:
            self.data["retry"] = (
                None
                if status is None
                else {
                    "status": str(status),
                    "attempt": attempt,
                    "until": time.time() + delay,
                }
            )
            self._changed(True)

    def finish(self, result, note="", exported=False):
        with self.lock:
            self._end("done" if result == "finished" or exported else result)
            for stage in self.stages.values():
                if stage["state"] == "waiting":
                    stage["state"] = "skipped"
            self.data.update(state=result, note=note, ended=time.time(), retry=None)
            self._changed(True)
            if self.data["mode"] != "export":
                _write(self.last, self.data)
