"""GitHub updates for local builds. No service, shell commands or API keys in the UI."""

import ctypes
import fcntl
import os
import platform
import plistlib
import re
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from update_git import UpdateError, fetch, origin, read_source

BUNDLE = "AppHarvest.app"
ID = "local.appharvest.desktop"
PLIST = "Contents/Info.plist"
PREFIX = BUNDLE + "/Contents/Resources/"
APP = Path(__file__).resolve().parents[2]
TARGET = Path.home() / "Applications" / BUNDLE
BASE = Path.home() / "Library/Application Support/AppHarvest"
REQUIRED = {
    "start.sh",
    "index.html",
    "ui.js",
    "ui.css",
    "AppHarvest.icns",
    "requirements.txt",
    "desktop.py",
    "harvest.py",
    "export.py",
    "insights.py",
    "routes.json",
    "updater.py",
    "update_git.py",
    "LICENSE.txt",
    "agent.py",
    "agent_reports.py",
    "agent_setup.py",
    "sync.js",
    "sync.css",
    "sync_progress.py",
    "sync_analytics.py",
    "sync_issues.py",
    "mark.svg",
    "insights.js",
    *(
        f"{section}.{ext}"
        for section in ("acquisition", "countries", "subscriptions")
        for ext in ("py", "js", "css")
    ),
}


@contextmanager
def exclusive(path):
    with path.open("a") as guard:
        try:
            fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise UpdateError(
                "Another window, sync or installer is active. Try again when it finishes."
            ) from None
        yield


def version(info):
    number, label = info.get("CFBundleVersion"), info.get("CFBundleShortVersionString")
    if (
        info.get("CFBundleIdentifier") != ID
        or info.get("CFBundleExecutable") != "AppHarvest"
        or info.get("CFBundlePackageType") != "APPL"
        or not isinstance(number, str)
        or not re.fullmatch(r"[1-9][0-9]{0,8}", number)
        or not isinstance(label, str)
        or not re.fullmatch(r"[0-9]{1,4}(?:\.[0-9]{1,4}){2}", label)
    ):
        raise UpdateError("The app identity or version is invalid.")
    return int(number), tuple(map(int, label.split(".")))


def metadata(app):
    try:
        if app.is_symlink() or (app / PLIST).resolve() != app.resolve() / PLIST:
            raise UpdateError("The app cannot be a link.")
        info = plistlib.loads((app / PLIST).read_bytes())
        version(info)
        return info
    except (OSError, ValueError, AttributeError, plistlib.InvalidFileException) as exc:
        raise UpdateError("Could not verify the existing AppHarvest bundle.") from exc


def release(files):
    info = plistlib.loads(files[BUNDLE + "/" + PLIST])
    version(info)
    if "AppHarvestCommit" in info or "AppHarvestTransport" in info:
        raise UpdateError("Unexpected installation metadata in the release.")
    return info


def run_tool(*args):
    try:
        subprocess.run(
            args,
            check=True,
            timeout=120,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        name = Path(args[0]).name
        raise UpdateError(
            f"{name} failed. Check the Apple Command Line Tools and disk space, then retry."
        ) from exc


def verify(app):
    run_tool(
        "/usr/bin/codesign", "--verify", "--strict", "--all-architectures", str(app)
    )


def build(work, files, sha, transport):
    """Compile only the committed Mac host with the installed compiler. Do not run fetched scripts."""
    info = release(files)
    minimum = tuple(map(int, info["LSMinimumSystemVersion"].split(".")))
    current = tuple(map(int, platform.mac_ver()[0].split(".")))
    if current < minimum:
        raise UpdateError("This release needs a newer macOS version.")
    if not all(files.get(PREFIX + key) for key in REQUIRED) or not files.get(
        "Source/desktop.m"
    ):
        raise UpdateError("The release is missing required files.")
    info.update(AppHarvestCommit=sha, AppHarvestTransport=transport)
    app = work / BUNDLE
    resources = app / "Contents/Resources"
    resources.mkdir(parents=True)
    binary = app / "Contents/MacOS/AppHarvest"
    binary.parent.mkdir()
    (app / PLIST).write_bytes(plistlib.dumps(info))
    source = work / "desktop.m"
    source.write_bytes(files["Source/desktop.m"])
    for path, data in files.items():
        if path.startswith(PREFIX):
            name = path[len(PREFIX) :]
            if not name or name != Path(name).name or name.startswith("."):
                raise UpdateError("Unexpected resource path.")
            if name.endswith(".py"):
                compile(data, name, "exec")
            with (resources / name).open("xb") as out:
                out.write(data)
    run_tool("/bin/bash", "-n", str(resources / "start.sh"))
    run_tool(
        "/usr/bin/xcrun",
        "clang",
        "-mmacosx-version-min=12.0",
        "-fno-objc-arc",
        "-O2",
        str(source),
        "-framework",
        "Foundation",
        "-framework",
        "AppKit",
        "-framework",
        "WebKit",
        "-o",
        str(binary),
    )
    run_tool("/usr/bin/codesign", "--force", "--sign", "-", str(app))
    verify(app)
    return info


def swap(a, b):
    # APFS RENAME_SWAP exchanges both nonempty directories atomically. No copy-over fallback.
    rename = ctypes.CDLL(None, use_errno=True).renamex_np
    rename.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint]
    rename.restype = ctypes.c_int
    if rename(os.fsencode(a), os.fsencode(b), 0x00000002):
        raise UpdateError(
            "macOS could not swap the apps. Check permissions and use the same APFS volume."
        )


def activate(app, old, staged, expected, updates):
    """Caller owns the session and sync locks. Only touch the app, never the archive."""
    if metadata(staged) != expected:
        raise UpdateError("The staged build changed. Please check again.")
    verify(staged)
    if old is None:
        if app.exists() or app.is_symlink():
            raise UpdateError("The installation location is already occupied.")
        staged.rename(app)
        return
    if metadata(app) != old or app.stat().st_uid != os.getuid():
        raise UpdateError("The installed app changed. Reopen it to check for updates.")
    if version(expected)[0] < version(old)[0] or version(expected)[1] < version(old)[1]:
        raise UpdateError("Refusing an older release.")
    previous = updates / "Previous"
    previous.mkdir(exist_ok=True)
    if previous.is_symlink():
        raise UpdateError("The backup directory cannot be a link.")
    backup = previous / BUNDLE
    if backup.exists() or backup.is_symlink():
        metadata(backup)
    # Preserve the existing backup until both the build and the exchange succeed.
    swap(app, staged)
    try:
        if backup.exists():
            swap(staged, backup)
        else:
            staged.rename(backup)
    except Exception:
        swap(app, staged)
        raise


def install(checkout):
    transport, sha = origin(checkout)
    updates = BASE / "Updates"
    updates.mkdir(parents=True, exist_ok=True)
    TARGET.parent.mkdir(exist_ok=True)
    with exclusive(updates / "session.lock"), exclusive(BASE / "lock"):
        old = metadata(TARGET) if TARGET.exists() or TARGET.is_symlink() else None
        print("Checking access to willnewcombe/AppHarvest-Mac on GitHub…", flush=True)
        cache = updates / "source.git"
        head, files = fetch(cache, transport, sha)
        if head != sha:
            raise UpdateError(
                "GitHub changed during setup. Start again with a fresh clone."
            )
        files = files or read_source(cache, sha)
        print("Building AppHarvest with your Mac’s developer tools…", flush=True)
        with tempfile.TemporaryDirectory(dir=updates) as folder:
            work = Path(folder)
            info = build(work, files, sha, transport)
            # Prove this Mac can exchange bundles across the two folders before
            # touching the user's installation. Both probes live in temporary folders.
            with tempfile.TemporaryDirectory(
                dir=TARGET.parent, prefix=".AppHarvest-"
            ) as probe:
                trial = Path(probe) / BUNDLE
                trial.mkdir()
                swap(work / BUNDLE, trial)
                verify(trial)
                swap(work / BUNDLE, trial)
            activate(TARGET, old, work / BUNDLE, info, updates)
        (updates / "manual").unlink(missing_ok=True)
        (updates / "error").unlink(missing_ok=True)
    print(f"Installed AppHarvest {info['CFBundleShortVersionString']} at {TARGET}")
    print("Automatic checks are on. You can change this in Settings.")
    subprocess.run(["/usr/bin/open", str(TARGET)], check=True)


class Updater:
    """The local engine outlives the window and finishes the pending swap on pipe EOF."""

    def __init__(self, base=BASE, app=APP):
        self.base, self.app = base, app
        self.root = base / "Updates"
        self.guard = self.worker = self.stage = self.expected = None
        self.automatic = self.enabled = False
        self.status = {
            "state": "unmanaged",
            "available": "",
            "checked": 0,
            "version": "",
            "message": "Standalone build. Use the GitHub installer for automatic updates.",
        }
        try:
            self.info = metadata(app)
            self.status["version"] = self.info["CFBundleShortVersionString"]
            if (
                app != TARGET
                or self.info.get("AppHarvestTransport") not in ("https", "ssh")
                or not re.fullmatch(
                    "[0-9a-f]{40}", self.info.get("AppHarvestCommit", "")
                )
            ):
                return
            self.root.mkdir(exist_ok=True, parents=True)
            guard = (self.root / "session.lock").open("a")
            try:
                fcntl.flock(guard, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                guard.close()
                self.status["message"] = (
                    "Another AppHarvest session is finishing. Reopen to enable updates."
                )
                return
            self.guard = guard
            self.enabled = not (self.root / "manual").exists()
            self._idle()
            if (self.root / "error").exists():
                self._set("error", (self.root / "error").read_text()[:240])
                (self.root / "error").unlink()
        except Exception:  # noqa: BLE001 - an update failure must never prevent opening the archive
            self._set(
                "error",
                "Could not initialise updates. Check the installation and folder permissions.",
            )

    def snapshot(self):
        return dict(self.status, enabled=self.enabled, managed=self.guard is not None)

    def _set(self, state, message, **kwargs):
        self.status = dict(self.status, state=state, message=message, **kwargs)

    def _idle(self):
        self._set(
            "idle",
            "Checks GitHub when you open AppHarvest."
            if self.enabled
            else "Automatic checks are off.",
            available="",
        )

    def toggle(self, enabled):
        if not self.guard or type(enabled) is not bool:
            return
        manual = self.root / "manual"
        if enabled:
            manual.unlink(missing_ok=True)
        else:
            manual.touch()
        self.enabled = enabled
        if not enabled and self.automatic and self.status["state"] == "ready":
            self._discard()
            self._idle()
        elif self.status["state"] == "idle":
            self._idle()
        if enabled:
            self.check(automatic=True)

    def check(self, automatic=False):
        if not self.guard or (
            automatic and (not self.enabled or self.status["state"] == "error")
        ):
            return
        if self.stage or (self.worker and self.worker.is_alive()):
            return
        self.automatic = automatic
        self._set("checking", "Checking GitHub…", available="")
        self.worker = threading.Thread(
            target=self._check, name="GitHub check", daemon=False
        )
        self.worker.start()

    def _check(self):
        try:
            with exclusive(self.root / "fetch.lock"):
                sha, files = fetch(
                    self.root / "source.git",
                    self.info["AppHarvestTransport"],
                    self.info["AppHarvestCommit"],
                )
            checked = int(time.time())
            old, label = version(self.info)
            if files:
                candidate = release(files)
                number, new_label = version(candidate)
                if number < old or new_label < label:
                    raise UpdateError(
                        "GitHub has an older build. Keeping your installed version."
                    )
                if number > old:
                    name = candidate["CFBundleShortVersionString"]
                    self._set(
                        "building",
                        f"Building {name} locally…",
                        checked=checked,
                        available=name,
                    )
                    self.stage = tempfile.TemporaryDirectory(dir=self.root)
                    self.expected = build(
                        Path(self.stage.name),
                        files,
                        sha,
                        self.info["AppHarvestTransport"],
                    )
                    self._set(
                        "ready",
                        f"Version {name} is ready. Quit AppHarvest to install it, then reopen.",
                    )
                    return
            self._set("current", "You’re up to date.", checked=checked)
        except UpdateError as exc:
            self._set("error", str(exc))
        except Exception:  # noqa: BLE001 - contain malformed releases without exposing their content
            self._set(
                "error",
                "This update could not be prepared. Your installed app is unchanged.",
            )
        finally:
            if self.automatic and not self.enabled:
                self._idle()
            if self.status["state"] != "ready":
                self._discard()

    def _discard(self):
        if self.stage:
            self.stage.cleanup()
        self.stage = self.expected = None

    def close(self, sync=None):
        if not self.guard:
            return
        try:
            if self.worker:
                self.worker.join()
            if self.status["state"] != "ready" or (self.automatic and not self.enabled):
                return
            if sync is not None:
                sync.wait()
            try:
                fcntl.flock(self.guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                # A second window reopened while this process was finishing. Let it update.
                return
            with exclusive(self.base / "lock"):
                activate(
                    self.app,
                    self.info,
                    Path(self.stage.name) / BUNDLE,
                    self.expected,
                    self.root,
                )
        except Exception as exc:  # noqa: BLE001 - report swap failures on next launch
            message = (
                str(exc)
                if isinstance(exc, UpdateError)
                else "Could not finish the update. Check folder permissions and retry."
            )
            (self.root / "error").write_text(message)
        finally:
            self._discard()
            self.guard.close()
            self.guard = None


if __name__ == "__main__":
    os.umask(0o077)
    try:
        if sys.platform != "darwin" or sys.argv[1:] != ["--install"]:
            raise UpdateError("Run Install.command on your Mac.")
        install(APP.parent)
    except UpdateError as exc:
        sys.exit(str(exc))
    except Exception as exc:  # noqa: BLE001 - do not log raw Git errors or credentials
        sys.exit(
            f"Setup could not finish ({type(exc).__name__}). Check your checkout, permissions and developer tools."
        )
