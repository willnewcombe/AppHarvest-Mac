"""Read versioned AppHarvest sources from the GitHub repository."""

import io
import os
import re
import shutil
import signal
import subprocess
from pathlib import Path


class UpdateError(Exception):
    """Safe to display. Never relay raw Git or helper output to the web view."""


_REMOTES = {
    "https": "https://github.com/willnewcombe/AppHarvest-Mac.git",
    "ssh": "git@github.com:willnewcombe/AppHarvest-Mac.git",
}
_MAX_BYTES = 16 * 1024 * 1024
_INVALID = "Unexpected update contents. Keep this version and check the repository."
_ACCESS = (
    "Could not read GitHub updates. Check your connection and repository access."
)
_ALLOWED = re.compile(
    rb"Source/desktop\.m|AppHarvest\.app/Contents/(?:Info\.plist|Resources/"
    rb"(?:start\.sh|[A-Za-z0-9][A-Za-z0-9_-]{0,99}\.(?:py|js|css|html|svg|icns|json|txt)))"
)


def _git(repo, *args, data=b"", error="Could not read the local update repository."):
    # No terminal, inherited repository, global URL rewrites, prompts or hooks.
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(
        GIT_TERMINAL_PROMPT="0",
        GIT_ASKPASS="/usr/bin/false",
        SSH_ASKPASS="/usr/bin/false",
        GIT_SSH_COMMAND="/usr/bin/ssh -o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=10",
        GH_PROMPT_DISABLED="1",
        GH_NO_UPDATE_NOTIFIER="1",
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_NO_REPLACE_OBJECTS="1",
        GIT_ALLOW_PROTOCOL=":".join(_REMOTES),
    )
    try:
        with subprocess.Popen(
            ["/usr/bin/git", "-c", "core.hooksPath=/dev/null", *args],
            cwd=repo,
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        ) as proc:
            try:
                output = proc.communicate(data, timeout=30)[0]
            except subprocess.TimeoutExpired:
                # A transport or credential helper may still be waiting after git exits.
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                raise UpdateError(
                    "Git timed out. Check your connection and retry."
                ) from None
            if proc.returncode:
                raise UpdateError(error)
            return output
    except OSError:
        raise UpdateError(
            "Git unavailable. Check the cache and Apple Command Line Tools."
        ) from None


def _sha(value):
    if not isinstance(value, str) or not re.fullmatch("[0-9a-f]{40}", value):
        raise UpdateError("The AppHarvest commit could not be verified.")
    return value


def _commit(repo, ref):
    return _sha(
        _git(repo, "rev-parse", "--verify", ref + "^{commit}")
        .strip()
        .decode("ascii", "replace")
    )


def origin(checkout: Path) -> tuple[str, str]:
    error = "Install from a clone of willnewcombe/AppHarvest-Mac on github.com."
    url = _git(
        checkout, "config", "--local", "--get-all", "remote.origin.url", error=error
    )
    url = (
        url.removesuffix(b"\n")
        .decode("ascii", "replace")
        .lower()
        .removesuffix("/")
        .removesuffix(".git")
    )
    if url == "https://github.com/willnewcombe/appharvest-mac":
        transport = "https"
    elif url in (
        "git@github.com:willnewcombe/appharvest-mac",
        "ssh://git@github.com/willnewcombe/appharvest-mac",
    ):
        transport = "ssh"
    else:
        raise UpdateError(error)
    return transport, _commit(checkout, "HEAD")


def read_source(repo: Path, sha: str) -> dict[str, bytes]:
    """Read raw blobs at a pinned commit. Never check out or run fetched scripts."""
    tree = _git(
        repo,
        "ls-tree",
        "-rlz",
        _sha(sha),
        "--",
        "Source/desktop.m",
        "AppHarvest.app/Contents",
    )
    entries = {}
    names = set()
    total = 0
    for record in tree.split(b"\0"):
        if not record:
            continue
        metadata, _, path = record.partition(b"\t")
        mode, kind, oid, size = metadata.split()
        if (
            mode not in (b"100644", b"100755")
            or kind != b"blob"
            or not size.isdigit()
            or not _ALLOWED.fullmatch(path)
            or path.lower() in names
        ):
            raise UpdateError(_INVALID)
        total += int(size)
        if len(entries) >= 128 or total > _MAX_BYTES:
            raise UpdateError(_INVALID)
        names.add(path.lower())
        entries[path.decode()] = oid, int(size)
    if not entries:
        raise UpdateError(_INVALID)
    raw = _git(
        repo,
        "cat-file",
        "--batch",
        data=b"".join(oid + b"\n" for oid, _ in entries.values()),
    )
    stream = io.BytesIO(raw)
    files = {}
    for path, (oid, size) in entries.items():
        if stream.readline() != oid + b" blob %d\n" % size:
            raise UpdateError(_INVALID)
        files[path] = stream.read(size)
        if stream.read(1) != b"\n":
            raise UpdateError(_INVALID)
    return files


def _helpers():
    # Let Git ask the existing helpers for access. Never store or erase credentials,
    # even when the network fails or GitHub refuses a request.
    commands = ["/usr/bin/git credential-osxkeychain"]
    if shutil.which("gh"):
        commands.insert(0, "gh auth git-credential")
    args = ["-c", "credential.helper="]
    for command in commands:
        helper = (
            'credential.helper=!f() { if test "$1" = get; then '
            + command
            + " get; fi; }; f"
        )
        args.extend(["-c", helper])
    return args


def fetch(cache: Path, transport: str, current: str) -> tuple[str, dict[str, bytes]]:
    """Fetch main only, retaining objects between checks in a dedicated bare cache."""
    _sha(current)
    if transport not in _REMOTES or cache.is_symlink():
        raise UpdateError("Unrecognised GitHub update configuration.")
    cache.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not any(cache.iterdir()):
        _git(cache, "init", "--bare", "--template=")
    if (
        not (cache / "HEAD").is_file()
        or _git(cache, "rev-parse", "--is-bare-repository").strip() != b"true"
    ):
        raise UpdateError("The AppHarvest update cache needs repair.")
    args = [
        "-c",
        "http.followRedirects=false",
        "-c",
        "fetch.fsckObjects=true",
        "fetch",
        "--quiet",
        "--no-tags",
        "--no-recurse-submodules",
        "--no-auto-gc",
        _REMOTES[transport],
        "refs/heads/main:refs/remotes/origin/main",
    ]
    helpers = _helpers() if transport == "https" else []
    _git(cache, *helpers, *args, error=_ACCESS)
    latest = _commit(cache, "refs/remotes/origin/main")
    if latest == current:
        return latest, {}
    _git(
        cache,
        "merge-base",
        "--is-ancestor",
        current,
        latest,
        error="GitHub main no longer follows the installed commit. Check the history before reinstalling.",
    )
    return latest, read_source(cache, latest)
