"""One experiment run at a time on a shared machine.

Mininet runs share Open vSwitch and the network namespaces, so two at once
break each other; a static run next to a Mininet run steals CPU and skews its
results. So every run (Mininet or static) holds an exclusive flock on
LOCK_PATH for its whole batch. The kernel drops the lock when the process
ends, even on a crash or Ctrl+C, so it can never go stale.

Another run in progress: stop with a message saying who is running what, or
with wait=True keep waiting (and say so every report_seconds).
"""

import fcntl
import getpass
import json
import os
import socket
import sys
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

LOCK_PATH = Path(
    os.environ.get(
        "EVALUATING_RNG_LOCK", "/run/lock/evaluating-rng-experiment.lock"
    )
)
POLL_SECONDS = 5
REPORT_SECONDS = 60


class RunInProgress(RuntimeError):
    """Another run holds the lock and we were told not to wait."""


def _user():
    return os.environ.get("SUDO_USER") or getpass.getuser()


def _open(path):
    path = Path(path)
    try:
        # Open an existing file without O_CREAT: in a sticky shared folder
        # like /run/lock, Linux (fs.protected_regular) refuses O_CREAT on a
        # file owned by another user, even for root.
        try:
            fd = os.open(path, os.O_RDWR)
        except FileNotFoundError:
            fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o666)
    except PermissionError:
        # Someone else (root) created it without write access for us; a
        # read-only descriptor can still take the lock.
        return os.open(path, os.O_RDONLY), False
    try:
        os.fchmod(fd, 0o666)  # so every teammate can open it, sudo or not
    except PermissionError:
        pass
    return fd, True


def _try_lock(fd, mode=fcntl.LOCK_EX):
    try:
        fcntl.flock(fd, mode | fcntl.LOCK_NB)
        return True
    except BlockingIOError:
        return False


def read_holder(path=None):
    """Who holds the lock, as written by the holder (empty dict if unknown)."""
    path = LOCK_PATH if path is None else path
    try:
        return json.loads(Path(path).read_text(encoding="utf-8") or "{}")
    except (OSError, ValueError):
        return {}


def _duration(seconds):
    seconds = int(max(0, seconds))
    hours, rest = divmod(seconds, 3600)
    minutes, seconds = divmod(rest, 60)
    if hours:
        return f"{hours}h{minutes:02d}m"
    if minutes:
        return f"{minutes}m{seconds:02d}s"
    return f"{seconds}s"


def describe(holder, now=None):
    if not holder:
        return "another experiment run (no details recorded)"
    now = time.time() if now is None else now
    running = ""
    if "started_epoch" in holder:
        running = f", running {_duration(now - holder['started_epoch'])}"
    return (
        f"the run by {holder.get('user', '?')} "
        f"(pid {holder.get('pid', '?')}, started {holder.get('started', '?')}"
        f"{running}, config {holder.get('config', '?')})"
    )


def run_in_progress(path=None):
    """Holder info if a run holds the lock, else None. Never blocks."""
    path = LOCK_PATH if path is None else path
    if not Path(path).exists():
        return None
    fd, _ = _open(path)
    try:
        # A shared lock only conflicts with a running (exclusive) holder.
        if _try_lock(fd, fcntl.LOCK_SH):
            fcntl.flock(fd, fcntl.LOCK_UN)
            return None
        return read_holder(path)
    finally:
        os.close(fd)


@contextmanager
def experiment_lock(
    config,
    wait=False,
    path=None,
    poll_seconds=POLL_SECONDS,
    report_seconds=REPORT_SECONDS,
    out=None,
    sleep=time.sleep,
    clock=time.monotonic,
):
    """Hold the experiment lock for the body; config is shown to whoever waits."""
    path = LOCK_PATH if path is None else path
    out = out or sys.stdout
    fd, writable = _open(path)
    try:
        if not _try_lock(fd):
            holder = read_holder(path)
            if not wait:
                raise RunInProgress(
                    f"Busy: {describe(holder)}.\n"
                    "Running at the same time breaks or skews both. Rerun with "
                    "--wait to start automatically when it finishes."
                )
            start = clock()
            print(
                f"[{datetime.now():%H:%M:%S}] Waiting for {describe(holder)} "
                f"to finish. Checking every {poll_seconds}s; Ctrl+C to give up.",
                file=out, flush=True,
            )
            last_report = start
            while not _try_lock(fd):
                sleep(poll_seconds)
                if clock() - last_report >= report_seconds:
                    last_report = clock()
                    print(
                        f"[{datetime.now():%H:%M:%S}] Still waiting "
                        f"({_duration(last_report - start)} so far) for "
                        f"{describe(read_holder(path))}.",
                        file=out, flush=True,
                    )
            print(
                f"[{datetime.now():%H:%M:%S}] The other run finished after "
                f"{_duration(clock() - start)} of waiting. Starting ours.",
                file=out, flush=True,
            )
        if writable:
            info = {
                "user": _user(),
                "pid": os.getpid(),
                "host": socket.gethostname(),
                "config": str(config),
                "started": f"{datetime.now():%Y-%m-%d %H:%M:%S}",
                "started_epoch": time.time(),
            }
            os.ftruncate(fd, 0)
            os.pwrite(fd, json.dumps(info).encode(), 0)
        try:
            yield
        finally:
            if writable:
                os.ftruncate(fd, 0)
    finally:
        os.close(fd)  # releases the lock
