"""Dedicated Chrome profile driven by Playwright (optional ``[browser]`` extra).

The installed Google Chrome is used (``channel="chrome"``) with its own
``--user-data-dir`` in ``$CLI_ANYTHING_TEAMS_HOME/chrome-profile``; the user's
default Chrome profile is never touched. Since Chrome 136 remote debugging is
ignored on the default profile, so a separate user data dir is also required.
"""

from __future__ import annotations

import contextlib
import os
import re
import socket
import subprocess
import sys
from typing import Any, Iterator, Optional

from cli_anything.teams.core import secure_fs, session
from cli_anything.teams.core.model import TranscriptError

INSTALL_HINT = 'pip install "cli-anything-teams[browser]"'
TEAMS_URL = "https://teams.cloud.microsoft/"
# Teams web hosts. After login Teams moves from teams.microsoft.com to
# teams.cloud.microsoft; both (and their subdomains) are first-class.
TEAMS_HOSTS = ("teams.cloud.microsoft", "teams.microsoft.com", "teams.live.com")
LOGIN_HOSTS = ("login.microsoftonline.com", "login.live.com", "login.microsoft.com",
               "login.windows.net", "account.live.com", "login.microsoftonline.us")


def _test_hosts() -> tuple[str, ...]:
    """Extra hosts treated as Teams in tests (``CLI_ANYTHING_TEAMS_TEST_HOSTS``)."""
    raw = os.environ.get("CLI_ANYTHING_TEAMS_TEST_HOSTS", "")
    return tuple(h.strip().lower() for h in raw.split(",") if h.strip())


def host_kind(host: Optional[str], path: str = "") -> str:
    """``teams`` / ``launcher`` / ``login`` / ``microsoft`` / ``other`` for a page host."""
    host = (host or "").lower().rstrip(".")
    is_teams = host in _test_hosts() or any(host == h or host.endswith("." + h) for h in TEAMS_HOSTS)
    if is_teams:
        return "launcher" if "/dl/launcher/" in (path or "").lower() else "teams"
    if host in LOGIN_HOSTS:
        return "login"
    if host.endswith((".microsoft.com", ".office.com", ".microsoft", ".sharepoint.com",
                      ".live.com", ".office.net", ".microsoftonline.com")):
        return "microsoft"
    return "other"
CHROME_APP_MAC = "/Applications/Google Chrome.app"


class BrowserError(TranscriptError):
    """Browser missing, profile busy, or the page could not be driven."""

    exit_code = 2


class ProfileBusy(BrowserError):
    """The dedicated profile is held by another live Chrome."""

    exit_code = 10


def profile_dir() -> str:
    """``$CLI_ANYTHING_TEAMS_CHROME_PROFILE`` or ``$CLI_ANYTHING_TEAMS_HOME/chrome-profile``.

    The override lets a separate state folder (e.g. a test library) reuse the
    signed-in profile without touching the real library.
    """
    override = os.environ.get("CLI_ANYTHING_TEAMS_CHROME_PROFILE", "").strip()
    if override:
        return os.path.abspath(os.path.expanduser(override))
    return os.path.join(session.state_dir(), "chrome-profile")


def require_playwright():
    """Import Playwright's sync API or explain how to install the extra."""
    if os.environ.get("CLI_ANYTHING_TEAMS_DISABLE_BROWSER", "").strip() == "1":
        raise BrowserError(f"automação de navegador indisponível; instale o extra: {INSTALL_HINT}")
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise BrowserError(
            "este comando precisa do Playwright, que não está instalado. "
            f"Instale o extra: {INSTALL_HINT} (usa o Google Chrome já instalado; "
            "não é preciso rodar 'playwright install')"
        ) from exc
    return sync_playwright


def check_chrome() -> None:
    if sys.platform == "darwin" and not os.path.isdir(CHROME_APP_MAC):
        raise BrowserError(f"Google Chrome não encontrado em {CHROME_APP_MAC}")


def _lock_target(path: str) -> Optional[str]:
    try:
        return os.readlink(os.path.join(path, "SingletonLock"))
    except OSError:
        return None


def _process_info(pid: int) -> Optional[tuple[int, str]]:
    """``(ppid, command)`` of a running process, or ``None``."""
    try:
        out = subprocess.run(["ps", "-o", "ppid=", "-o", "command=", "-p", str(pid)],
                             capture_output=True, text=True, timeout=5).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    if not out:
        return None
    ppid, _, cmd = out.partition(" ")
    try:
        return int(ppid), cmd.strip()
    except ValueError:
        return None


def _is_chrome_for(cmd: str, profile: str) -> bool:
    """A Chrome main process started with ``--user-data-dir`` = ``profile``."""
    if "Chrome" not in cmd or "--type=" in cmd:
        return False
    candidates = {profile, os.path.abspath(profile), os.path.realpath(profile)}
    return any(f"--user-data-dir={c}" in cmd for c in candidates)


def _is_cli(cmd: str) -> bool:
    return bool(re.search(r"(^|/)(cli-anything-teams|sea-teams)(\s|$)", cmd))


def describe_command(cmd: str) -> str:
    """Short, path-free description of a process command line."""
    m = re.search(r"(cli-anything-teams|sea-teams)((?:\s+(?:--json|auth|meeting|login|status|probe|fetch|list|"
                  r"logout|--check))*)", cmd)
    if m:
        return (m.group(1) + m.group(2)).strip()
    if "Google Chrome" in cmd:
        return "Google Chrome"
    return os.path.basename(cmd.split()[0]) if cmd else "?"


def profile_holder(path: Optional[str] = None) -> Optional[dict[str, Any]]:
    """Who holds the dedicated profile, from Chrome's ``SingletonLock`` (``host-pid``).

    Returns ``None`` when the profile is free or the lock is stale (dead process on
    this machine; Chrome takes such a lock over by itself).
    """
    path = path or profile_dir()
    target = _lock_target(path)
    if target is None:
        return None
    host, _, pid_s = target.rpartition("-")
    try:
        pid = int(pid_s)
    except ValueError:
        return {"pid": None, "chrome_alive": True, "holder": "Google Chrome", "holder_pid": None,
                "other_host": False}
    same_host = host == socket.gethostname()
    info = _process_info(pid) if same_host else None
    if same_host and (info is None or not _is_chrome_for(info[1], path)):
        return None  # stale lock: dead pid, or the pid now belongs to something else
    holder, holder_pid = "Google Chrome", pid
    cur = info
    for _ in range(6):  # walk up: Chrome <- playwright node driver <- python cli
        if cur is None:
            break
        ppid, cmd = cur
        if _is_cli(cmd):
            holder, holder_pid = describe_command(cmd), None
            break
        if ppid <= 1:
            break
        nxt = _process_info(ppid)
        if nxt and _is_cli(nxt[1]):
            holder, holder_pid = describe_command(nxt[1]), ppid
            break
        cur = nxt
    return {"pid": pid, "chrome_alive": True, "holder": holder, "holder_pid": holder_pid,
            "other_host": not same_host}


def profile_in_use(path: Optional[str] = None) -> bool:
    return profile_holder(path) is not None


def busy_message(h: dict[str, Any]) -> str:
    who = h["holder"] + (f" (pid {h['holder_pid']})" if h.get("holder_pid") else
                         f" (Chrome pid {h['pid']})" if h.get("pid") else "")
    if h["holder"].startswith(("cli-anything-teams", "sea-teams")):
        how = ("termine esse comando (conclua o login na janela dele ou use Ctrl+C no terminal "
               "onde ele roda) e tente de novo")
    else:
        how = "feche a janela do Chrome que usa o perfil da CLI e tente de novo"
    return f"o perfil do Chrome da CLI está em uso por {who}; {how}"


@contextlib.contextmanager
def open_context(headless: bool = False, profile: str | None = None,
                 extra_args: Optional[list[str]] = None) -> Iterator:
    """Yield a persistent Playwright context on the dedicated profile; always closed."""
    sync_playwright = require_playwright()
    check_chrome()
    profile = profile or profile_dir()
    session.secure_state_dir(create=True)
    secure_fs.ensure_private_dir(profile)
    holder = profile_holder(profile)
    if holder is not None:
        raise ProfileBusy(busy_message(holder))
    with sync_playwright() as pw:
        try:
            ctx = pw.chromium.launch_persistent_context(
                profile,
                channel="chrome",
                headless=headless,
                accept_downloads=False,
                no_viewport=not headless,
                args=["--no-first-run", "--no-default-browser-check"] + list(extra_args or []),
                # Ctrl+C reaches us as KeyboardInterrupt: we close Chrome ourselves so
                # cookies are flushed and the profile lock is released.
                handle_sigint=False,
            )
        except Exception as exc:  # playwright.Error and launch failures
            raise BrowserError(f"não foi possível abrir o Chrome com o perfil dedicado: {exc}") from exc
        try:
            yield ctx
        finally:
            with contextlib.suppress(Exception):
                ctx.close()
