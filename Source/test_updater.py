"""Exercise the real bundle layout and release lifecycle with no GitHub account."""

import platform
import plistlib
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import updater as u

HERE = Path(__file__).resolve().parents[1]
INITIAL = "a" * 40
LATEST = "b" * 40


def source(number=6, label="0.6.0"):
    prefix = HERE / u.BUNDLE / "Contents/Resources"
    files = {
        u.PREFIX + p.name: p.read_bytes()
        for p in prefix.iterdir()
        if p.is_file() and not p.name.startswith(".") and p.suffix != ".pyc"
    }
    files["Source/desktop.m"] = (HERE / "Source/desktop.m").read_bytes()
    info = u.metadata(HERE / u.BUNDLE)
    info.update(CFBundleVersion=str(number), CFBundleShortVersionString=label)
    files[u.BUNDLE + "/" + u.PLIST] = plistlib.dumps(info)
    return files


def fake_swap(a, b):
    tmp = b.with_name("swap")
    b.rename(tmp)
    a.rename(b)
    tmp.rename(a)


class PersonalUpdates(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name).resolve()
        self.app = home / "Applications" / u.BUNDLE
        self.base = home / "Application Support/AppHarvest"
        self.base.mkdir(parents=True)
        self.backup = self.base / "Updates/Previous" / u.BUNDLE
        self.enter(patch.multiple(u, TARGET=self.app, BASE=self.base))
        self.tools = self.enter(patch.object(u, "run_tool"))
        self.exchange = self.enter(patch.object(u, "swap", side_effect=fake_swap))
        self.fetch = self.enter(
            patch.object(u, "fetch", return_value=(LATEST, source()))
        )
        self.enter(patch.object(platform, "mac_ver", return_value=("15.5", None, None)))
        initial = u.release(source(5, "0.5.0"))
        initial.update(AppHarvestTransport="https", AppHarvestCommit=INITIAL)
        (self.app / "Contents").mkdir(parents=True)
        (self.app / u.PLIST).write_bytes(plistlib.dumps(initial))

    def enter(self, cm):
        value = cm.start()
        self.addCleanup(cm.stop)
        return value

    def manager(self):
        manager = u.Updater(self.base, self.app)
        self.addCleanup(manager.close)
        return manager

    def check(self, manager, state="ready", automatic=True):
        manager.check(automatic=automatic)
        manager.worker.join(10)
        self.assertEqual(manager.snapshot()["state"], state, manager.snapshot())

    def test_setup_installs_from_pinned_source_and_preflights_access(self):
        self.app.rename(self.app.with_name("prior"))
        self.fetch.return_value = (INITIAL, {})
        with (
            patch.object(u, "origin", return_value=("https", INITIAL)),
            patch.object(u, "read_source", return_value=source(5, "0.5.0")) as read,
            patch("subprocess.run") as run,
            patch("builtins.print"),
        ):
            u.install(HERE)
            read.assert_called_once_with(self.base / "Updates/source.git", INITIAL)
            run.assert_called_once_with(["/usr/bin/open", str(self.app)], check=True)
        self.assertEqual(u.metadata(self.app)["AppHarvestCommit"], INITIAL)
        self.assertTrue(self.manager().snapshot()["enabled"])

    def test_auto_swap_only_after_quit_and_sync_then_roll_backup(self):
        manager = self.manager()
        self.check(manager)
        manager.check()
        self.fetch.assert_called_once()
        self.assertEqual(u.metadata(self.app)["AppHarvestCommit"], INITIAL)
        sync = Mock()
        sync.wait.side_effect = lambda: self.assertFalse(self.exchange.called)
        manager.close(sync)
        sync.wait.assert_called_once()
        self.assertEqual(u.metadata(self.app)["AppHarvestCommit"], LATEST)
        self.assertEqual(u.metadata(self.backup)["AppHarvestCommit"], INITIAL)
        self.assertFalse((self.app / "Contents/Resources/account.json").exists())
        self.fetch.return_value = ("c" * 40, source(7, "0.7.0"))
        manager = self.manager()
        self.check(manager)
        manager.close()
        self.assertEqual(u.metadata(self.app)["CFBundleVersion"], "7")
        self.assertEqual(u.metadata(self.backup)["AppHarvestCommit"], LATEST)

    def test_disabled_persists_and_manual_works(self):
        m = self.manager()
        m.toggle(False)
        m.close()
        m = self.manager()
        m.check(automatic=True)
        self.fetch.assert_not_called()
        self.check(m, automatic=False)
        m.close()
        self.assertEqual(u.metadata(self.app)["AppHarvestCommit"], LATEST)
        self.assertFalse(self.manager().snapshot()["enabled"])

    def test_turn_off_cancels_staged_automatic_update(self):
        m = self.manager()
        self.check(m)
        m.toggle(False)
        m.close()
        self.exchange.assert_not_called()

    def test_unmanaged_build_never_touches_github(self):
        (self.app / u.PLIST).write_bytes(source()[u.BUNDLE + "/" + u.PLIST])
        m = self.manager()
        self.assertFalse(m.snapshot()["managed"])
        m.toggle(True)
        m.check()
        self.fetch.assert_not_called()

    def test_equal_build_skips_compile_and_lower_version_rejected(self):
        m = self.manager()
        self.fetch.return_value = LATEST, source(5, "0.5.0")
        self.check(m, "current")
        self.fetch.return_value = LATEST, source(6, "0.4.0")
        self.check(m, "error", False)
        self.fetch.return_value = LATEST, source(4, "0.7.0")
        self.check(m, "error", False)
        self.tools.assert_not_called()

    def test_offline_then_missing_resource_then_compile_failure(self):
        m = self.manager()
        self.fetch.side_effect = u.UpdateError("Offline")
        self.check(m, "error")
        self.assertEqual(m.snapshot()["message"], "Offline")
        self.fetch.side_effect = None
        files = source()
        del files[u.PREFIX + "ui.js"]
        self.fetch.return_value = LATEST, files
        self.check(m, "error", False)
        self.tools.assert_not_called()
        self.fetch.return_value = LATEST, source()
        self.tools.side_effect = u.UpdateError("compiler unavailable")
        self.check(m, "error", False)
        m.close()
        self.exchange.assert_not_called()

    def test_rechecks_staged_signature_on_quit_and_reports_failure(self):
        m = self.manager()
        self.check(m)
        self.tools.side_effect = u.UpdateError("Signature changed")
        m.close()
        self.exchange.assert_not_called()
        self.assertEqual(self.manager().snapshot()["message"], "Signature changed")

    def test_wrong_bundle_and_modified_target_are_rejected(self):
        files = source()
        files[u.BUNDLE + "/" + u.PLIST] = plistlib.dumps(
            dict(u.release(files), CFBundleIdentifier="unrelated")
        )
        self.fetch.return_value = LATEST, files
        m = self.manager()
        self.check(m, "error")
        self.fetch.return_value = LATEST, source()
        self.check(m, automatic=False)
        (self.app / u.PLIST).write_bytes(source(8, "0.8.0")[u.BUNDLE + "/" + u.PLIST])
        m.close()
        self.exchange.assert_not_called()

    def test_other_open_session_or_locked_archive_prevents_swap(self):
        first = self.manager()
        self.check(first)
        second = self.manager()
        first.close()
        self.check(second)
        with u.exclusive(self.base / "lock"):
            second.close()
        self.exchange.assert_not_called()

    def test_failed_exchange_keeps_the_old_app(self):
        m = self.manager()
        self.check(m)
        self.exchange.side_effect = u.UpdateError("Volume does not support exchange")
        m.close()
        self.assertEqual(u.metadata(self.app)["AppHarvestCommit"], INITIAL)
        self.assertEqual(self.manager().snapshot()["state"], "error")


@unittest.skipUnless(
    sys.platform == "darwin", "Requires a Mac with Command Line Tools and APFS"
)
class NativeUpdates(unittest.TestCase):
    def test_compile_sign_swap_and_verify_real_app(self):
        # Uses only a temp folder. No network, login, app launch or Developer ID.
        with tempfile.TemporaryDirectory() as raw:
            home = Path(raw).resolve()
            for folder in ("a", "b"):
                (home / folder).mkdir()
            initial = u.build(home / "a", source(5, "0.5.0"), INITIAL, "https")
            update = u.build(home / "b", source(), LATEST, "https")
            app = home / "a" / u.BUNDLE
            u.activate(app, initial, home / "b" / u.BUNDLE, update, home)
            u.verify(app)
            u.verify(home / "Previous" / u.BUNDLE)
            self.assertEqual(u.metadata(app), update)
            self.assertEqual(u.metadata(home / "Previous" / u.BUNDLE), initial)
