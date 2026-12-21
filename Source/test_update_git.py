"""Exercise updater transport and blob validation using only local repositories."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import update_git as updates


class GitUpdateTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name) / "git checkout"
        self.cache = Path(tmp.name) / "Application Support/cache.git"
        self.repo.mkdir()
        self.git("init", "--template=", "-b", "main")
        self.git("remote", "add", "origin", updates._REMOTES["https"])
        self.contents = self.repo / "AppHarvest.app/Contents"
        self.resources = self.contents / "Resources"
        self.resources.mkdir(parents=True)
        (self.repo / "Source").mkdir()
        (self.repo / "Source/desktop.m").write_bytes(b"host")
        (self.repo / "Install.command").write_bytes(b"never execute me")
        (self.contents / "Info.plist").write_bytes(b"plist")
        (self.resources / "start.sh").write_bytes(b"start")
        self.first = self.commit()

    def git(self, *args):
        return (
            subprocess.check_output(
                [
                    "/usr/bin/git",
                    "-c",
                    "user.email=test@localhost",
                    "-c",
                    "user.name=Test",
                    "-c",
                    "commit.gpgsign=false",
                    "-c",
                    "core.hooksPath=/dev/null",
                    *args,
                ],
                cwd=self.repo,
            )
            .decode()
            .strip()
        )

    def commit(self):
        self.git("add", ".")
        self.git("commit", "-m", "fixture")
        return self.git("rev-parse", "HEAD")

    def test_origin_rejects_rewrites_credentials_and_lookalikes(self):
        for url, protocol in [
            ("git@github.com:willnewcombe/AppHarvest-Mac.git", "ssh"),
            ("ssh://git@github.com/willnewcombe/AppHarvest-Mac", "ssh"),
            ("https://github.com/willnewcombe/AppHarvest-Mac", "https"),
            ("https://github.com/willnewcombe/AppHarvest-Mac.git", "https"),
            ("https://token@github.com/willnewcombe/AppHarvest-Mac", None),
            ("https://github.com.example/willnewcombe/AppHarvest-Mac", None),
            ("https://github.com/willnewcombe/Another", None),
        ]:
            self.git("remote", "set-url", "origin", url)
            if protocol:
                self.assertEqual(updates.origin(self.repo), (protocol, self.first))
            else:
                with self.assertRaises(updates.UpdateError) as caught:
                    updates.origin(self.repo)
                self.assertNotIn("token", str(caught.exception))

    def test_bare_fetch_forward_only_and_uncommitted_files_excluded(self):
        with patch.dict(updates._REMOTES, {"file": self.repo.as_uri()}):
            self.assertEqual(
                updates.fetch(self.cache, "file", self.first), (self.first, {})
            )
            icon = self.resources / "AppHarvest.icns"
            icon.write_bytes(b"\xff\x00\n")
            second = self.commit()
            icon.write_bytes(b"uncommitted")
            with patch.dict(os.environ, GIT_DIR="/no/repo"):
                sha, files = updates.fetch(self.cache, "file", self.first)
            self.assertEqual(sha, second)
            self.assertEqual(files, updates.read_source(self.repo, second))
            self.assertEqual(
                files["AppHarvest.app/Contents/Resources/AppHarvest.icns"],
                b"\xff\x00\n",
            )
            self.assertNotIn("Install.command", files)
            self.assertFalse((self.cache / "Source").exists())
            self.git("reset", "--hard", self.first)
            with self.assertRaises(updates.UpdateError):
                updates.fetch(self.cache, "file", second)
            (self.resources / "new.py").write_bytes(b"alternate history")
            self.commit()
            with self.assertRaises(updates.UpdateError):
                updates.fetch(self.cache, "file", second)

    def test_unexpected_resources_and_symlinks(self):
        bad = self.resources / "extra.sh"
        bad.write_bytes(b"ignored")
        with self.assertRaises(updates.UpdateError):
            updates.read_source(self.repo, self.commit())
        bad.unlink()
        (self.resources / "link.py").symlink_to("start.sh")
        with self.assertRaises(updates.UpdateError):
            updates.read_source(self.repo, self.commit())

    def test_reject_unknown_transport_commit_and_oversize(self):
        with self.assertRaises(updates.UpdateError):
            updates.fetch(self.cache, "file", self.first)
        with self.assertRaises(updates.UpdateError):
            updates.read_source(self.repo, "HEAD")
        with (
            patch.object(updates, "_MAX_BYTES", 2),
            self.assertRaises(updates.UpdateError),
        ):
            updates.read_source(self.repo, self.first)

    def test_https_helpers_only_read_credentials(self):
        # Fake the gh helper and exercise Git's real fill/approve/reject protocol.
        helper = self.repo / "gh"
        helper.write_text(
            "#!/bin/sh\n"
            'echo "$@" >> actions\n'
            "echo username=fixture\n"
            "echo password=fixture\n"
        )
        helper.chmod(0o700)
        config = {"PATH": str(self.repo) + os.pathsep + os.environ["PATH"]}
        with patch.dict(os.environ, config):
            helpers = updates._helpers()
            self.assertIn("gh auth git-credential", helpers[3])
            self.assertIn("credential-osxkeychain", helpers[5])
            url = b"protocol=https\nhost=appharvest-fixture.invalid\n\n"
            reply = updates._git(self.repo, *helpers, "credential", "fill", data=url)
            self.assertIn(b"username=fixture", reply)
            for operation in ("approve", "reject"):
                updates._git(self.repo, *helpers, "credential", operation, data=reply)
        self.assertEqual(
            (self.repo / "actions").read_text(), "auth git-credential get\n"
        )
