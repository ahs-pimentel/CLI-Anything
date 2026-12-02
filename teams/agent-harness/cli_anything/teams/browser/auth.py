"""``auth login``, ``auth status`` and ``auth logout`` for the dedicated Chrome profile.

The CLI never asks for, reads, logs or stores passwords or MFA codes: the owner
types them in the Chrome window.

Session detection combines independent signals (none of them alone decides):

- **page kind** (``chrome.host_kind``): a Teams host (``teams.cloud.microsoft``,
  ``teams.microsoft.com``, ``teams.live.com``), the "open in the app" launcher,
  a Microsoft login host, another Microsoft page or something else;
- **login form** on the page (``input[type=password]``, ``loginfmt``…);
- **Teams session cookies**: *names* of the cookies the browser context holds for
  Teams hosts (``authtoken``, ``skypetoken_asm``…). Values are never read.
  A signed-out profile only has ``clocale``, ``MUIDB``, ``platformId`` and
  ``msal.cache.encryption``;
- **MSAL cache**: account and id-token counts in web storage, from key *names*.
  MSAL v4 (used by Teams web on ``teams.cloud.microsoft``) writes keys such as
  ``msal.2|<homeId>|login.windows.net|idtoken|…`` and encrypts the values
  (cookie ``msal.cache.encryption``); the first version of this detector only
  knew the older ``…-idtoken-…`` / ``msal.account.keys`` names, which is why a
  real login was never seen;
- **app shell**: how many ``data-tid`` elements and landmarks the page has.

``signed_out``: login host or login form. ``signed_in``: a Teams page without a
login form and with a Teams session cookie or MSAL account, seen in
:data:`STABLE_POLLS` consecutive readings and not before :data:`MIN_SETTLE`
seconds (Teams first shows ``/v2/`` and only then redirects a signed-out
profile to the login page). Everything else is ``pending``.

``auth.json`` in the state folder keeps only timestamps and the detected state.
"""

from __future__ import annotations

import json
import os
import re
import select
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from typing import Any, Callable, Optional
from urllib.parse import urlsplit

from cli_anything.teams.browser import chrome
from cli_anything.teams.browser.chrome import host_kind
from cli_anything.teams.browser.masking import mask_host, mask_url
from cli_anything.teams.core import secure_fs, session

STABLE_POLLS = 3          # consecutive signed_in readings needed
POLL_SECONDS = 2.0
MIN_SETTLE = 8.0          # seconds after opening Teams before signed_in is trusted
PROGRESS_EVERY = 10.0     # login: status line period
HINT_AFTER = 60.0         # login: explain and offer Enter after this long

# Cookie names that only exist for a signed-in Teams session (names, never values).
SESSION_COOKIES = ("authtoken", "skypetoken_asm", "authtoken_asm")

DETECT_JS = r"""
async (debug) => {
  // Counts (and, with debug, key NAMES) only: no storage value leaves the page,
  // except the length of the msal.account.keys list.
  const LAUNCHER_RE = /continue on this browser|continuar neste navegador|use the web app|usar o aplicativo web/i;
  const keys = st => { const out = []; try { for (let i = 0; i < st.length; i++) out.push(st.key(i) || ''); } catch (e) {} return out; };
  const lk = keys(window.localStorage), sk = keys(window.sessionStorage);
  const all = lk.concat(sk);
  // MSAL key formats: v2/v3 "<homeId>-login.windows.net-idtoken-…" and
  // "msal.account.keys"; v4 "msal.2|<homeId>|login.windows.net|idtoken|…" and
  // "msal.2.account.keys". Teams encrypts the VALUES; key names stay readable.
  let accounts = 0;
  try {
    for (const k of lk) {
      if (/^msal(\.\d+)?\.account\.keys$/i.test(k)) {
        const v = JSON.parse(localStorage.getItem(k) || '[]');
        accounts = Math.max(accounts, Array.isArray(v) ? v.length : 0);
      }
    }
  } catch (e) {}
  const accountKeys = all.filter(k => /(^|[-|])account([-|]|$)/i.test(k) && /msal|login\.windows\.net/i.test(k)).length;
  const form = !!document.querySelector(
    'input[type=password], input[name=loginfmt], #i0116, #i0118, input[name=otc]');
  const launcher = Array.from(document.querySelectorAll('button, a')).some(
    el => LAUNCHER_RE.test((el.innerText || el.getAttribute('aria-label') || '').trim()));
  let idb = null;
  if (debug && window.indexedDB && indexedDB.databases) {
    try { idb = (await indexedDB.databases()).map(d => d.name || ''); } catch (e) { idb = []; }
  }
  return {
    msal_accounts: accounts,
    msal_id_tokens: all.filter(k => /[-|]idtoken[-|]/i.test(k)).length,
    msal_account_entries: accountKeys,
    msal_keys: all.filter(k => /msal/i.test(k)).length,
    local_keys: lk.length, session_keys: sk.length,
    login_form: form,
    launcher: launcher || /\/dl\/launcher\//i.test(location.pathname),
    data_tid_count: document.querySelectorAll('[data-tid]').length,
    has_main: !!document.querySelector('main, [role=main]'),
    nav_count: document.querySelectorAll('nav, [role=navigation], [role=toolbar], [role=tablist]').length,
    ready: document.readyState,
    key_names: debug ? all.slice(0, 300) : null,
    idb_names: idb,
  };
}
"""

_EMPTY_SIGNALS = {"msal_accounts": 0, "msal_id_tokens": 0, "msal_account_entries": 0, "msal_keys": 0, "local_keys": 0,
                  "session_keys": 0, "login_form": False, "launcher": False, "data_tid_count": 0,
                  "has_main": False, "nav_count": 0, "ready": "unknown", "key_names": None,
                  "idb_names": None}

KIND_LABELS = {
    "teams": "página do Teams",
    "launcher": "tela 'abrir no aplicativo' do Teams",
    "login": "página de login da Microsoft",
    "microsoft": "outra página da Microsoft",
    "other": "página fora da Microsoft",
    "none": "nenhuma página aberta",
}


def auth_file() -> str:
    return os.path.join(session.state_dir(), "auth.json")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def load_record() -> dict[str, Any]:
    try:
        with open(auth_file(), encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def save_record(update: dict[str, Any]) -> dict[str, Any]:
    data = load_record()
    data.update(update)
    session.secure_state_dir(create=True)
    with secure_fs.open_private(auth_file()) as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    return data


# ── signals and classification ───────────────────────────────────
def app_shell(signals: dict[str, Any]) -> bool:
    return signals.get("data_tid_count", 0) >= 15 and (
        bool(signals.get("has_main")) or signals.get("nav_count", 0) > 0)


def cookie_signals(cookies: list[dict[str, Any]]) -> dict[str, Any]:
    """Names of cookies on Teams hosts (values are dropped right away)."""
    teams_names: set[str] = set()
    for c in cookies:
        dom = (c.get("domain") or "").lstrip(".")
        if host_kind(dom) in ("teams", "launcher"):
            teams_names.add(c.get("name", ""))
    return {"teams_cookie_count": len(teams_names),
            "session_cookie": any(n in teams_names for n in SESSION_COOKIES),
            "session_cookie_names": sorted(n for n in teams_names if n in SESSION_COOKIES)}


def classify(url: str, signals: dict[str, Any], cookies: Optional[dict[str, Any]] = None) -> str:
    """``signed_in`` / ``signed_out`` / ``pending`` for one page (one reading)."""
    parts = urlsplit(url)
    kind = host_kind(parts.hostname, parts.path)
    if kind == "login" or signals.get("login_form"):
        return "signed_out"
    if kind not in ("teams", "launcher"):
        return "pending"
    cookies = cookies or {}
    if cookies.get("session_cookie") or signals.get("msal_accounts", 0) > 0 \
            or signals.get("msal_id_tokens", 0) > 0:
        return "signed_in"
    return "pending"


def explain(reading: dict[str, Any]) -> str:
    """Human description of a reading, without URLs or identifiers."""
    kind = reading.get("kind", "none")
    label = KIND_LABELS.get(kind, kind)
    if kind in ("microsoft", "other") and reading.get("host_shape"):
        label += f" ({reading['host_shape']})"
    if reading["state"] == "signed_in":
        return f"{label}: sessão ativa"
    if reading["state"] == "signed_out":
        return f"{label}: pedindo login"
    missing = []
    if kind == "teams":
        if not reading["cookies"].get("session_cookie"):
            missing.append("cookie de sessão do Teams")
        if not reading["app_shell"]:
            missing.append("interface do aplicativo")
    return f"{label}" + (f": ainda sem {', '.join(missing)}" if missing else ": aguardando")


def _read_page(page, debug: bool) -> dict[str, Any]:
    try:
        signals = page.evaluate(DETECT_JS, debug)
    except Exception:  # navigation in progress, closed page
        signals = dict(_EMPTY_SIGNALS)
    parts = urlsplit(page.url)
    return {"page": page, "url": page.url, "kind": host_kind(parts.hostname, parts.path),
            "host_shape": mask_host(parts.hostname), "signals": signals}


_KIND_PRIORITY = {"teams": 0, "launcher": 1, "login": 2, "microsoft": 3, "other": 4}


def read_context(ctx, debug: bool = False) -> dict[str, Any]:
    """One reading of the whole browser context: best page + Teams cookie names."""
    try:
        cookies = cookie_signals(ctx.cookies())
    except Exception:
        cookies = cookie_signals([])
    pages = [_read_page(p, debug) for p in ctx.pages if not p.is_closed()]
    if not pages:
        return {"state": "pending", "kind": "none", "host_shape": "", "cookies": cookies,
                "app_shell": False, "signals": dict(_EMPTY_SIGNALS), "pages": [], "page": None}
    for r in pages:
        r["state"] = classify(r["url"], r["signals"], cookies)
        r["app_shell"] = app_shell(r["signals"])
    order = {"signed_in": 0, "pending": 1, "signed_out": 2}
    best = min(pages, key=lambda r: (order[r["state"]] if r["kind"] == "teams" else 3,
                                     _KIND_PRIORITY.get(r["kind"], 9)))
    if best["kind"] != "teams":  # no Teams page: the most informative one decides
        best = min(pages, key=lambda r: (_KIND_PRIORITY.get(r["kind"], 9),))
    return {"state": best["state"], "kind": best["kind"], "host_shape": best["host_shape"],
            "cookies": cookies, "app_shell": best["app_shell"], "signals": best["signals"],
            "pages": pages, "page": best["page"]}


# ── diagnostics (``--debug``) ─────────────────────────────────────
_SHAPES = [
    (re.compile(r"(?i)\b(https?://)[^|/\s]+"), r"\1<host>"),
    (re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+"), "<email>"),
    (re.compile(r"\{?[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\}?"), "<guid>"),
    (re.compile(r"[A-Za-z0-9+/=_-]{24,}"), "<b64>"),
    (re.compile(r"\b[0-9a-fA-F]{8,}\b"), "<hex>"),
    (re.compile(r"\d{3,}"), "<n>"),
]


def key_shape(name: str) -> str:
    """Shape of a storage/cookie/database name: ids, e-mails and numbers masked."""
    out = name or ""
    for rx, repl in _SHAPES:
        out = rx.sub(repl, out)
    return out[:80]


def diagnostic_entry(reading: dict[str, Any], elapsed: float) -> dict[str, Any]:
    pages = []
    for r in reading.get("pages", []):
        sig = r["signals"]
        pages.append({
            "kind": r["kind"], "host_shape": r["host_shape"], "url_shape": mask_url(r["url"]),
            "state": r["state"], "login_form": sig.get("login_form"), "launcher": sig.get("launcher"),
            "app_shell": r["app_shell"], "data_tid_count": sig.get("data_tid_count"),
            "has_main": sig.get("has_main"), "nav_count": sig.get("nav_count"),
            "msal_accounts": sig.get("msal_accounts"), "msal_id_tokens": sig.get("msal_id_tokens"),
            "msal_account_entries": sig.get("msal_account_entries"),
            "msal_keys": sig.get("msal_keys"), "local_keys": sig.get("local_keys"),
            "session_keys": sig.get("session_keys"),
            "storage_key_shapes": dict(Counter(key_shape(k) for k in (sig.get("key_names") or []))
                                       .most_common(60)),
            "indexeddb_name_shapes": sorted({key_shape(n) for n in (sig.get("idb_names") or [])})[:40],
        })
    return {"elapsed_seconds": round(elapsed, 1), "state": reading["state"], "kind": reading["kind"],
            "cookies": {k: v for k, v in reading["cookies"].items()}, "pages": pages}


def _cookie_names_by_host(ctx) -> dict[str, list[str]]:
    by: dict[str, set] = {}
    try:
        for c in ctx.cookies():
            dom = (c.get("domain") or "").lstrip(".")
            if host_kind(dom) in ("teams", "launcher", "login", "microsoft"):
                by.setdefault(mask_host(dom), set()).add(key_shape(c.get("name", "")))
    except Exception:
        pass
    return {h: sorted(v) for h, v in sorted(by.items())}


def write_diagnostics(data: dict[str, Any]) -> str:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    path = os.path.join(session.state_dir(), "diagnostics", f"auth-{stamp}.json")
    session.secure_state_dir(create=True)
    secure_fs.private_parent(path, session.state_dir())
    with secure_fs.open_private(path) as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    return path


def start_url() -> str:
    """Teams web; ``CLI_ANYTHING_TEAMS_START_URL`` overrides it (tests use a local page)."""
    return os.environ.get("CLI_ANYTHING_TEAMS_START_URL", "").strip() or chrome.TEAMS_URL


def _profile_fields() -> dict[str, Any]:
    prof = chrome.profile_dir()
    holder = chrome.profile_holder(prof) if os.path.isdir(prof) else None
    record = load_record()
    return {
        "profile": prof,
        "profile_exists": os.path.isdir(prof),
        "profile_in_use": holder is not None,
        "profile_holder": holder["holder"] if holder else None,
        "last_login_detected_at": record.get("last_login_detected_at"),
        "last_check_at": record.get("last_check_at"),
        "last_check_state": record.get("last_check_state"),
        "checked_now": False,
    }


def wait_for_state(ctx, timeout: float, debug: bool = False,
                   on_reading: Optional[Callable[[dict[str, Any], float], None]] = None,
                   stop_on_signed_out: bool = True) -> tuple[str, dict[str, Any], list]:
    """Poll the context until ``signed_out`` or a stable ``signed_in`` (or timeout)."""
    started = time.monotonic()
    seen_in = 0
    trace: list[dict[str, Any]] = []
    reading: dict[str, Any] = {"state": "pending", "kind": "none", "cookies": {}, "app_shell": False,
                               "signals": dict(_EMPTY_SIGNALS), "pages": []}
    while True:
        elapsed = time.monotonic() - started
        reading = read_context(ctx, debug)
        if debug:
            trace.append(diagnostic_entry(reading, elapsed))
        if on_reading:
            on_reading(reading, elapsed)
        if reading["state"] == "signed_out" and stop_on_signed_out:
            return "signed_out", reading, trace
        seen_in = seen_in + 1 if reading["state"] == "signed_in" else 0
        if seen_in >= STABLE_POLLS and elapsed >= MIN_SETTLE:
            return "signed_in", reading, trace
        if elapsed >= timeout:
            return "pending", reading, trace
        page = reading.get("page")
        try:
            (page or ctx.pages[0]).wait_for_timeout(int(POLL_SECONDS * 1000))
        except Exception:
            time.sleep(POLL_SECONDS)


# ── status ───────────────────────────────────────────────────────
def status(check: bool = False, headless: bool = True, timeout: float = 45.0,
           debug: bool = False) -> dict[str, Any]:
    """Session state without exposing cookies or tokens.

    Without ``check``: from the profile folder and ``auth.json`` only (no browser).
    With ``check``: open the profile, load Teams' start page and classify it.
    With ``debug`` (implies ``check``): also write the masked signals of every
    reading to ``$CLI_ANYTHING_TEAMS_HOME/diagnostics/auth-<date-time>.json``.
    """
    check = check or debug
    out = _profile_fields()
    record = load_record()
    if not out["profile_exists"] and not check:
        out["state"] = "no_profile"
        return out
    if not check:
        out["state"] = record.get("last_check_state") or (
            "signed_in" if record.get("last_login_detected_at") else "unknown")
        out["state_from"] = "record" if record else "none"
        return out
    with chrome.open_context(headless=headless) as ctx:
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        try:
            page.goto(start_url(), wait_until="domcontentloaded", timeout=timeout * 1000)
        except Exception as exc:
            raise chrome.BrowserError(f"não foi possível carregar o Teams: {type(exc).__name__}") from exc
        state, reading, trace = wait_for_state(ctx, timeout, debug)
        cookie_hosts = _cookie_names_by_host(ctx) if debug else None
        final = mask_url(page.url)
    state = state if state != "pending" else "indeterminate"
    save_record({"last_check_at": _now(), "last_check_state": state})
    out.update({"state": state, "state_from": "browser", "checked_now": True,
                "final_url_shape": final, "page_kind": reading["kind"],
                "reason": explain(dict(reading, state=state if state != "indeterminate" else "pending")),
                "signals": {"session_cookie": reading["cookies"].get("session_cookie", False),
                            "app_shell": reading["app_shell"],
                            "msal_accounts": reading["signals"].get("msal_accounts", 0),
                            "login_form": reading["signals"].get("login_form", False)},
                "launcher_interstitial": bool(reading["signals"].get("launcher"))})
    if debug:
        out["diagnostics_path"] = write_diagnostics({
            "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "decision": state, "rules": {"stable_polls": STABLE_POLLS, "min_settle_seconds": MIN_SETTLE,
                                         "session_cookie_names": list(SESSION_COOKIES)},
            "cookie_name_shapes_by_host": cookie_hosts, "readings": trace,
            "privacy": "só hosts mascarados, contagens e formas de nomes; nenhum valor",
        })
    return out


# ── login ────────────────────────────────────────────────────────
def _stdin_enter_pressed() -> bool:
    """Non-blocking: did the owner press Enter? (only on an interactive terminal)."""
    try:
        if not sys.stdin or not sys.stdin.isatty():
            return False
        ready, _, _ = select.select([sys.stdin], [], [], 0)
        if ready:
            sys.stdin.readline()
            return True
    except (OSError, ValueError):
        pass
    return False


def confirm_reading(reading: dict[str, Any]) -> tuple[bool, str]:
    """Validate an owner's "I'm in" against the page: Teams page, no login form,
    and a session cookie or the loaded app shell."""
    if reading["kind"] != "teams":
        return False, f"a janela não está numa página do Teams ({KIND_LABELS.get(reading['kind'])})"
    if reading["signals"].get("login_form"):
        return False, "a página ainda mostra um formulário de login"
    if reading["cookies"].get("session_cookie") or reading["app_shell"]:
        return True, "confirmado pelo dono e pela página"
    return False, "a página do Teams ainda não tem cookie de sessão nem a interface carregada"


def login(timeout: float = 600.0, notify: Optional[Callable[[str], None]] = None,
          progress_every: float = PROGRESS_EVERY, hint_after: float = HINT_AFTER,
          enter_pressed: Callable[[], bool] = _stdin_enter_pressed,
          headless: bool = False) -> dict[str, Any]:
    """Open a visible Chrome window on Teams and wait until the session is active.

    Prints the page kind every ``progress_every`` seconds; after ``hint_after``
    seconds without a session it explains what is missing and accepts Enter as
    the owner's confirmation, which is then validated by :func:`confirm_reading`.
    Ctrl+C closes Chrome cleanly before leaving.
    """
    notify = notify or (lambda _m: None)
    state = {"last_print": -1e9, "hinted": False, "confirmed": None, "last_msg": ""}

    def on_reading(reading: dict[str, Any], elapsed: float) -> None:
        msg = explain(reading)
        if elapsed - state["last_print"] >= progress_every or (msg != state["last_msg"] and
                                                               elapsed - state["last_print"] >= 3):
            notify(f"[{int(elapsed):>3} s] {msg}")
            state["last_print"], state["last_msg"] = elapsed, msg
        if elapsed >= hint_after and not state["hinted"] and reading["state"] != "signed_in":
            state["hinted"] = True
            notify("Ainda não deu para confirmar a sessão. Se você já entrou e vê o Teams na janela, "
                   "pressione Enter aqui para confirmar (a CLI confere a página antes de aceitar). "
                   "Se a janela estiver no login, conclua-o; para desistir, use Ctrl+C.")
        if state["hinted"] and reading["state"] != "signed_in" and enter_pressed():
            ok, why = confirm_reading(reading)
            notify(("Confirmado: " if ok else "Ainda não: ") + why)
            if ok:
                state["confirmed"] = why
                raise _Confirmed()

    detected_by = "signals"
    try:
        with chrome.open_context(headless=headless) as ctx:
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            try:
                page.goto(start_url(), wait_until="domcontentloaded", timeout=60000)
            except Exception:
                pass  # redirects to the login page may interrupt the first load
            notify("Conclua o login na janela do Chrome (a CLI não lê senha nem código de MFA).")
            try:
                result, reading, _ = wait_for_state(ctx, timeout, on_reading=on_reading,
                                                    stop_on_signed_out=False)
            except _Confirmed:
                result, detected_by = "signed_in", "owner_confirmed"
            if result != "signed_in":
                if not [p for p in ctx.pages if not p.is_closed()]:
                    raise chrome.BrowserError("a janela do Chrome foi fechada antes de o login terminar")
                raise chrome.BrowserError(
                    f"login não detectado em {int(timeout)} s (última leitura: {explain(reading)}); "
                    "rode 'auth login' de novo, aumente --timeout ou confira com 'auth status --check --debug'")
            # give Teams a moment to persist its session before closing
            try:
                ctx.pages[0].wait_for_timeout(5000)
            except Exception:
                time.sleep(5)
    except KeyboardInterrupt:
        raise chrome.BrowserError("login interrompido (Ctrl+C); o Chrome da CLI foi fechado") from None
    rec = save_record({"last_login_detected_at": _now(), "last_check_at": _now(),
                       "last_check_state": "signed_in", "detected_by": detected_by})
    return {"state": "signed_in", "profile": chrome.profile_dir(), "detected_by": detected_by,
            "last_login_detected_at": rec["last_login_detected_at"]}


class _Confirmed(Exception):
    """Internal: the owner confirmed with Enter and the page agreed."""


# ── logout ───────────────────────────────────────────────────────
def _trash_dir() -> str:
    return os.path.join(os.path.expanduser("~"), ".Trash")


def _remove_tree_per_file(root: str) -> int:
    """Delete files one by one, then the empty folders (no ``rm -rf``)."""
    count = 0
    for dirpath, dirnames, filenames in os.walk(root, topdown=False):
        for name in filenames:
            os.remove(os.path.join(dirpath, name))
            count += 1
        for name in dirnames:
            path = os.path.join(dirpath, name)
            if os.path.islink(path):
                os.remove(path)
            else:
                os.rmdir(path)
    os.rmdir(root)
    return count


def logout(delete: bool = False) -> dict[str, Any]:
    """Remove the dedicated profile: to the Trash (default) or file by file (``delete``)."""
    prof = chrome.profile_dir()
    out: dict[str, Any] = {"profile": prof, "removed": False, "method": None, "moved_to": None}
    if os.path.isdir(prof):
        holder = chrome.profile_holder(prof)
        if holder is not None:
            raise chrome.BrowserError(chrome.busy_message(holder))
        if delete:
            out["files_removed"] = _remove_tree_per_file(prof)
            out["method"] = "deleted"
        else:
            trash = _trash_dir()
            os.makedirs(trash, exist_ok=True)
            target = os.path.join(trash, f"cli-anything-teams-chrome-profile-{int(time.time())}")
            try:
                os.rename(prof, target)
            except OSError as exc:
                raise chrome.BrowserError(
                    f"não foi possível mover o perfil para a Lixeira ({exc}); use 'auth logout --delete'"
                ) from exc
            out["method"] = "trash"
            out["moved_to"] = target
        out["removed"] = True
    if os.path.isfile(auth_file()):
        os.remove(auth_file())
    return out
