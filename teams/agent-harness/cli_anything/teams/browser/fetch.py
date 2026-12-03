"""``meeting list`` and ``meeting fetch``: read a transcript from Teams web, read-only.

Path (verified with a real session, see TEAMS.md): Teams web → Calendar app
(Outlook web embedded, month view) → event card → "Exibir recapitulação" →
Stream player → "Transcrição" tab → virtualized transcript list, scrolled to the
end. There is no download button and the player's transcript file is encrypted,
so the text is read from the screen.

Panel structure (Stream player, ``xplatplugins.aspx`` frame):

- scroller ``#scrollToTargetTargetedFocusZone`` (``data-is-scrollable``);
- one ``div[id^=entry-]`` per speaker turn with a header
  (``[class*=itemDisplayName]`` = speaker, ``[id^=Header-timestamp]`` = ``m:ss``
  or ``h:mm:ss`` from the meeting start);
- one or more ``[data-transcript-entry-id]`` sub-entries (``role=listitem``,
  ``aria-posinset``/``aria-setsize`` over the whole transcript) holding the text;
  the id has the same ``<guid>/<n>`` form as the ``.vtt`` cue utterance key;
- event rows (``[class*=eventText]``, e.g. "started transcription") are dropped.

Completeness proof: every position ``1..aria-setsize`` read exactly once, the
scroller reached its bottom, the last position read equals the declared total,
and start times are non-decreasing. Otherwise nothing is saved (or, with
``allow_partial``, it is saved flagged as partial).

Read-only: every click goes through :func:`probe.guarded_click`; the only
interactions are calendar navigation, opening an event card (closed with
Escape), "View recap", the Transcript tab and scrolling, with human pacing.
"""

from __future__ import annotations

import hashlib
import os
import random
import re
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any, Callable, Optional

from cli_anything.teams.browser import chrome, probe
from cli_anything.teams.browser.auth import start_url, wait_for_state
from cli_anything.teams.core import meeting_meta
from cli_anything.teams.core.model import ParseResult, Segment, TranscriptError
from cli_anything.teams.core.normalizer import DEFAULT_MAX_GAP, normalize
from cli_anything.teams.core.progname import prog_name
from cli_anything.teams.core.textsearch import fold

VIEWPORT = {"width": 2400, "height": 4000}
# Pacing (seconds). Tests lower them; CLI_ANYTHING_TEAMS_WARMUP overrides the first one.
WARMUP_SECONDS = 12.0      # after Teams loads, before opening the calendar
NAV_PAUSE = 1.5            # between navigation clicks
SCROLL_PAUSE = 0.8         # between scroll steps
CARD_WAIT = 12.0           # max wait for the event card to fill in
SETTLE_MIN = 3.0           # min wait for the month grid after navigating   # month view shows every event; few scroll steps
MONTHS_PT = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto",
             "setembro", "outubro", "novembro", "dezembro"]
MONTHS_EN = ["january", "february", "march", "april", "may", "june", "july", "august",
             "september", "october", "november", "december"]
NEXT_BUTTON = re.compile(r"mês seguinte|próximo mês|next month|seguinte|next", re.IGNORECASE)
PREV_BUTTON = re.compile(r"mês anterior|previous month|anterior|previous", re.IGNORECASE)
MONTH_LABEL = re.compile(r"(janeiro|fevereiro|março|marco|abril|maio|junho|julho|agosto|setembro|outubro|"
                         r"novembro|dezembro|january|february|march|april|may|june|july|august|september|"
                         r"october|november|december)\s+(?:de\s+)?(\d{4})", re.IGNORECASE)
EVENT_RE = re.compile(
    r",\s*(\d{1,2}):(\d{2})\s*(?:a|até|ate|para|to|-|–)\s*(\d{1,2}):(\d{2})\s*,\s*[^,]+,\s*"
    r"(\d{1,2})\s+de\s+([A-Za-zçÇ]+)\s+de\s+(\d{4})", re.IGNORECASE)
EVENT_RE_EN = re.compile(
    r",\s*(\d{1,2}):(\d{2})\s*(AM|PM)?\s*(?:to|-|–)\s*(\d{1,2}):(\d{2})\s*(AM|PM)?\s*,\s*[^,]+,\s*"
    r"([A-Za-z]+)\s+(\d{1,2}),?\s+(\d{4})", re.IGNORECASE)
# Icon alt texts that Outlook prepends to an event label once icons load
# ("Ícone de reunião, <title>, …"); seen a few seconds after the grid renders.
ICON_PREFIX = re.compile(r"^\s*(?:ícone|icone|icon)\b[^,]{0,40},\s*", re.IGNORECASE)
ORGANIZER_ME = re.compile(r"você é o organizador|você é a organizadora|you are the organi[sz]er|"
                          r"you're the organi[sz]er", re.IGNORECASE)
ORGANIZER_ANY = re.compile(r"organizador|organizadora|organi[sz]er", re.IGNORECASE)


# ── errors (distinct exit codes) ─────────────────────────────────
class SessionExpired(chrome.BrowserError):
    exit_code = 3


class MeetingNotFound(chrome.BrowserError):
    exit_code = 4


class AmbiguousMeeting(chrome.BrowserError):
    exit_code = 5


class NoRecap(chrome.BrowserError):
    exit_code = 6


class NoTranscript(chrome.BrowserError):
    exit_code = 7


class IncompleteTranscript(chrome.BrowserError):
    exit_code = 8


class UnexpectedScreen(chrome.BrowserError):
    exit_code = 9


class FetchTimeout(chrome.BrowserError):
    exit_code = 11


# ── calendar parsing ─────────────────────────────────────────────
@dataclass
class CalendarEvent:
    title: str
    start: datetime
    end: datetime
    label: str = field(repr=False, default="")

    def as_dict(self) -> dict[str, Any]:
        return {"title": self.title, "date": self.start.date().isoformat(),
                "start": self.start.strftime("%H:%M"), "end": self.end.strftime("%H:%M"),
                "start_iso": self.start.isoformat(timespec="minutes")}


def _month_number(name: str) -> Optional[int]:
    n = fold(name)
    for i, m in enumerate(MONTHS_PT):
        if fold(m) == n:
            return i + 1
    for i, m in enumerate(MONTHS_EN):
        if m == n:
            return i + 1
    return None


def _h24(h: int, ampm: Optional[str]) -> int:
    if not ampm:
        return h
    ampm = ampm.upper()
    return (h % 12) + (12 if ampm == "PM" else 0)


def parse_event_label(label: str) -> Optional[CalendarEvent]:
    """``"<title>, 15:00 a 16:00, Quinta-feira, 27 de Novembro de 2026, …"`` → event.

    The title may contain commas: it is everything before the time range. All-day
    events (no time range) return ``None``.
    """
    m = EVENT_RE.search(label)
    if m:
        h1, m1, h2, m2, d, mon, y = m.groups()
        month = _month_number(mon)
        if not month:
            return None
        try:
            start = datetime(int(y), month, int(d), int(h1), int(m1))
            end = datetime(int(y), month, int(d), int(h2), int(m2))
        except ValueError:
            return None
    else:
        m = EVENT_RE_EN.search(label)
        if not m:
            return None
        h1, m1, ap1, h2, m2, ap2, mon, d, y = m.groups()
        month = _month_number(mon)
        if not month:
            return None
        try:
            start = datetime(int(y), month, int(d), _h24(int(h1), ap1 or ap2), int(m1))
            end = datetime(int(y), month, int(d), _h24(int(h2), ap2), int(m2))
        except ValueError:
            return None
    if end < start:
        end += timedelta(days=1)
    title = label[: m.start()].strip().rstrip(",").strip()
    while ICON_PREFIX.match(title):
        title = ICON_PREFIX.sub("", title, count=1).strip()
    if not title:
        return None
    return CalendarEvent(title=title, start=start, end=end, label=label)


def parse_clock(text: str) -> Optional[float]:
    """``"3:25"``/``"1:02:03"`` → seconds."""
    parts = (text or "").strip().split(":")
    if not 2 <= len(parts) <= 3 or not all(p.isdigit() for p in parts):
        return None
    nums = [int(p) for p in parts]
    if len(nums) == 2:
        return nums[0] * 60 + nums[1]
    return nums[0] * 3600 + nums[1] * 60 + nums[2]


# Turn label "<speaker> 1 hora 2 minutos 3 segundos" (pt) / "<speaker> 2 minutes 3 seconds" (en).
SPOKEN_TIME = re.compile(
    r"(?:(\d+)\s+(?:horas?|hours?))?\s*(?:(\d+)\s+(?:minutos?|minutes?))?\s*"
    r"(?:(\d+)\s+(?:segundos?|seconds?))?\s*$",
    re.IGNORECASE)


def parse_turn_label(label: str) -> tuple[Optional[str], Optional[float]]:
    """Speaker and start (seconds) from a turn's accessible label."""
    m = SPOKEN_TIME.search(label or "")
    if not m or not any(m.groups()):
        return (label.strip() or None) if label else None, None
    h, mi, s = (int(g) if g else 0 for g in m.groups())
    speaker = label[: m.start()].strip(" ,") or None
    return speaker, float(h * 3600 + mi * 60 + s)


def entry_time(e: dict[str, Any]) -> Optional[float]:
    _, t = parse_turn_label(e.get("label") or "")
    return t if t is not None else parse_clock(e.get("time") or "")


def entry_speaker(e: dict[str, Any]) -> Optional[str]:
    sp, _ = parse_turn_label(e.get("label") or "")
    return sp or e.get("speaker") or None


def select_events(events: list[CalendarEvent], title: str, day: Optional[date] = None,
                  since: Optional[date] = None, until: Optional[date] = None,
                  at: Optional[str] = None) -> list[CalendarEvent]:
    """Events whose title contains ``title`` (case/accent-insensitive) in the date window."""
    key = fold(title.strip())
    out = []
    for ev in events:
        d = ev.start.date()
        if day and d != day:
            continue
        if since and d < since:
            continue
        if until and d > until:
            continue
        if key and key not in fold(ev.title):
            continue
        out.append(ev)
    if at and len(out) > 1:
        hh, mm = (int(x) for x in at.split(":"))
        target = hh * 60 + mm
        best = min(abs(ev.start.hour * 60 + ev.start.minute - target) for ev in out)
        out = [ev for ev in out if abs(ev.start.hour * 60 + ev.start.minute - target) == best and best <= 30]
    elif at and len(out) == 1:
        hh, mm = (int(x) for x in at.split(":"))
        if abs(out[0].start.hour * 60 + out[0].start.minute - (hh * 60 + mm)) > 30:
            out = []
    # the same event can be listed twice by the month grid (e.g. spanning cells)
    uniq: dict[tuple, CalendarEvent] = {}
    for ev in out:
        uniq.setdefault((fold(ev.title), ev.start), ev)
    return sorted(uniq.values(), key=lambda e: e.start)


def organizer_status(card_text: str) -> Optional[bool]:
    """``True`` owner organizes, ``False`` someone else does, ``None`` unknown."""
    if ORGANIZER_ME.search(card_text or ""):
        return True
    if ORGANIZER_ANY.search(card_text or ""):
        return False
    return None


# ── panel reading ────────────────────────────────────────────────
COLLECT_JS = r"""
() => {
  // Only the list's own rows: the player also keeps a hidden search copy of each
  // entry (same data-transcript-entry-id, no aria-posinset, header text mixed in).
  // The scroller is the first scrollable ancestor of a transcript row (the
  // player has other elements with the same id/attributes, e.g. the notes tab).
  // Pick, among the row's scrollable ancestors and the frame's own document, the
  // one with the largest scroll height: inner elements may also be scrollable.
  const row = document.querySelector('[data-transcript-entry-id][aria-posinset]');
  let sc = null;
  if (row) {
    const cands = [];
    for (let a = row.parentElement; a; a = a.parentElement) {
      if (a.scrollHeight > a.clientHeight + 5 && /(auto|scroll)/.test(getComputedStyle(a).overflowY)) cands.push(a);
    }
    const se = document.scrollingElement || document.documentElement;
    if (se && se.scrollHeight > se.clientHeight + 5) cands.push(se);
    cands.forEach(c => { if (!sc || c.scrollHeight > sc.scrollHeight) sc = c; });
  }
  // remember it: past the rendered rows (a stalled list) there may be no row to start from
  if (sc) window.__cliTranscriptScroller = sc;
  else if (window.__cliTranscriptScroller && window.__cliTranscriptScroller.isConnected) sc = window.__cliTranscriptScroller;
  const out = [];
  document.querySelectorAll('[data-transcript-entry-id][aria-posinset]').forEach(el => {
    const entry = el.closest('[id^=entry-]') || el.parentElement;
    const event = /eventText/.test(el.className || '');
    const nameEl = entry && entry.querySelector('[class*=itemDisplayName], [class*=eventSpeakerName]');
    const timeEl = entry && entry.querySelector('[id^=Header-timestamp]');
    let text = '';
    if (!event) {
      const clone = el.cloneNode(true);
      clone.querySelectorAll('[aria-hidden=true], [class*=screenReader]').forEach(n => n.remove());
      text = (clone.textContent || '').replace(/\s+/g, ' ').trim();
    }
    out.push({
      id: el.getAttribute('data-transcript-entry-id'),
      pos: parseInt(el.getAttribute('aria-posinset') || '0') || null,
      setsize: parseInt(el.getAttribute('aria-setsize') || '0') || null,
      event: event,
      label: entry ? (entry.getAttribute('aria-label') || '').trim() : '',
      speaker: nameEl ? (nameEl.textContent || '').trim() : null,
      time: timeEl ? (timeEl.textContent || '').trim() : null,
      text: text,
    });
  });
  return {
    entries: out,
    scroll: sc ? {top: sc.scrollTop, height: sc.scrollHeight, client: sc.clientHeight} : null,
  };
}
"""

SCROLL_JS = r"""
(args) => {
  // The scroller is the first scrollable ancestor of a transcript row (the
  // player has other elements with the same id/attributes, e.g. the notes tab).
  // Pick, among the row's scrollable ancestors and the frame's own document, the
  // one with the largest scroll height: inner elements may also be scrollable.
  const row = document.querySelector('[data-transcript-entry-id][aria-posinset]');
  let sc = null;
  if (row) {
    const cands = [];
    for (let a = row.parentElement; a; a = a.parentElement) {
      if (a.scrollHeight > a.clientHeight + 5 && /(auto|scroll)/.test(getComputedStyle(a).overflowY)) cands.push(a);
    }
    const se = document.scrollingElement || document.documentElement;
    if (se && se.scrollHeight > se.clientHeight + 5) cands.push(se);
    cands.forEach(c => { if (!sc || c.scrollHeight > sc.scrollHeight) sc = c; });
  }
  // remember it: past the rendered rows (a stalled list) there may be no row to start from
  if (sc) window.__cliTranscriptScroller = sc;
  else if (window.__cliTranscriptScroller && window.__cliTranscriptScroller.isConnected) sc = window.__cliTranscriptScroller;
  if (!sc) return null;
  if (args.to_top) sc.scrollTop = 0; else sc.scrollTop = sc.scrollTop + Math.floor(sc.clientHeight * args.fraction);
  return {top: sc.scrollTop, height: sc.scrollHeight, client: sc.clientHeight};
}
"""


@dataclass
class PanelRead:
    entries: dict[str, dict[str, Any]]
    declared_total: Optional[int]
    reached_bottom: bool
    stalled: bool
    steps: int
    seconds: float
    conflicts: int = 0

    def ordered(self) -> list[dict[str, Any]]:
        return sorted(self.entries.values(), key=lambda e: (e["pos"] or 10**9, e["id"]))


def _pause(base: float, jitter: float = 0.35) -> float:
    return max(0.05, base * (1 + random.uniform(-jitter, jitter)))


def read_panel(frame, page, *, step_fraction: float = 0.7, pause: float = 0.8,
               stall_steps: int = 8, timeout: float = 600.0,
               progress: Optional[Callable[[int, Optional[int]], None]] = None) -> PanelRead:
    """Scroll the virtualized list top to bottom, merging overlapping windows by entry id."""
    started = time.monotonic()
    # let the first window render: same entry count twice in a row
    prev = -1
    for _ in range(20):
        n = frame.evaluate("() => document.querySelectorAll('[data-transcript-entry-id][aria-posinset]').length")
        if n and n == prev:
            break
        prev = n
        page.wait_for_timeout(500)
    frame.evaluate(SCROLL_JS, {"to_top": True, "fraction": 0})
    page.wait_for_timeout(int(_pause(pause) * 1000))
    entries: dict[str, dict[str, Any]] = {}
    declared: Optional[int] = None
    no_new, steps, conflicts = 0, 0, 0
    bottom = False
    while True:
        snap = frame.evaluate(COLLECT_JS)
        new = 0
        for e in snap["entries"]:
            if not e["id"]:
                continue
            if e["setsize"]:
                declared = max(declared or 0, e["setsize"])
            old = entries.get(e["id"])
            if old is None:
                entries[e["id"]] = e
                new += 1
            elif old["text"] != e["text"]:
                conflicts += 1
                if len(e["text"]) > len(old["text"]):   # a partly rendered row
                    entries[e["id"]] = e
        sc = snap["scroll"]
        if sc is None:
            raise UnexpectedScreen("o painel de transcrição não tem a área de rolagem esperada")
        bottom = sc["top"] + sc["client"] >= sc["height"] - 2
        if progress:
            progress(len(entries), declared)
        no_new = 0 if new else no_new + 1
        complete_count = declared is not None and len(entries) >= declared
        if bottom and (complete_count or (declared is None and no_new >= 2)):
            return PanelRead(entries, declared, True, False, steps, time.monotonic() - started, conflicts)
        # At the bottom with fewer entries than declared: the list may still be
        # loading; keep waiting (and nudging) until it stalls.
        if no_new >= stall_steps:
            return PanelRead(entries, declared, bottom, True, steps, time.monotonic() - started, conflicts)
        if time.monotonic() - started > timeout:
            raise FetchTimeout(f"leitura do painel passou de {int(timeout)} s "
                               f"({len(entries)} falas lidas de {declared or '?'})")
        frame.evaluate(SCROLL_JS, {"to_top": False, "fraction": step_fraction})
        steps += 1
        page.wait_for_timeout(int(_pause(pause) * 1000))


def check_completeness(read: PanelRead) -> dict[str, Any]:
    """Evidence that the read covers the whole transcript."""
    ordered = read.ordered()
    positions = [e["pos"] for e in ordered if e["pos"]]
    declared = read.declared_total
    expected = set(range(1, declared + 1)) if declared else None
    missing = sorted(expected - set(positions)) if expected else []
    dup_positions = len(positions) - len(set(positions))
    times = [entry_time(e) for e in ordered if not e["event"]]
    known = [t for t in times if t is not None]
    monotonic = all(b >= a for a, b in zip(known, known[1:]))
    last_is_last = bool(declared) and bool(positions) and max(positions) == declared
    ok = (read.reached_bottom and not read.stalled and monotonic and not dup_positions
          and (not declared or (not missing and last_is_last)))
    return {
        "complete": ok,
        "entries_read": len(ordered),
        "declared_total": declared,
        "missing_positions": len(missing),
        "first_missing_positions": missing[:10],
        "duplicate_positions": dup_positions,
        "reached_bottom": read.reached_bottom,
        "stalled": read.stalled,
        "last_read_is_last": last_is_last if declared else None,
        "times_monotonic": monotonic,
        "entries_without_time": sum(1 for t in times if t is None),
        "text_conflicts_between_windows": read.conflicts,
        "scroll_steps": read.steps,
        "read_seconds": round(read.seconds, 1),
    }


def build_parse_result(read: PanelRead, event: CalendarEvent) -> ParseResult:
    """Panel entries → segments for the stage 1 normalizer."""
    ordered = read.ordered()
    speech = [e for e in ordered if not e["event"] and e["text"]]
    dropped = sum(1 for e in ordered if e["event"])
    warnings = ["o painel não traz horário de fim; o fim de cada fala foi estimado pelo início da seguinte",
                "horários do painel têm resolução de segundos"]
    segments: list[Segment] = []
    starts = []
    last_known = 0.0
    no_time = 0
    for e in speech:
        t = entry_time(e)
        if t is None:
            no_time += 1
            t = last_known
        last_known = t
        starts.append(t)
    duration = (event.end - event.start).total_seconds()
    for i, e in enumerate(speech):
        start = starts[i]
        if i + 1 < len(speech):
            end = max(start, starts[i + 1])
        elif duration and duration >= start:
            end = max(start, min(duration, start + 60.0))
        else:
            end = start
        key = e["id"].rsplit("-", 1)[0] if re.search(r"/\d+-\d+$", e["id"]) else e["id"]
        segments.append(Segment(start=float(start), end=float(end), text=e["text"],
                                speaker=entry_speaker(e), cue_id=e["id"], utterance_key=key,
                                end_estimated=True, line=e["pos"]))
    if no_time:
        warnings.append(f"{no_time} fala(s) sem horário no painel; usado o horário da anterior")
    if not segments:
        raise NoTranscript("o painel de transcrição está vazio")
    meeting = {"title": event.title, "duration_seconds": duration}
    return ParseResult(segments=segments, format="teams-web", layout="stream-transcript-panel",
                       meeting=meeting, warnings=warnings, dropped_notices=dropped)


def meeting_pseudo_path(event: CalendarEvent) -> str:
    """Stable id of a calendar meeting for de-duplication (no title in clear)."""
    h = hashlib.sha256(f"{fold(event.title)}|{event.start.isoformat()}".encode("utf-8")).hexdigest()[:16]
    return f"teams-web://calendar/{event.start.strftime('%Y-%m-%dT%H:%M')}/{h}"


def content_sha(parsed: ParseResult) -> str:
    h = hashlib.sha256()
    for s in parsed.segments:
        h.update(f"{s.start}|{s.speaker}|{s.text}\n".encode("utf-8"))
    return h.hexdigest()


def build_document(read: PanelRead, event: CalendarEvent, completeness: dict[str, Any],
                   organizer_is_owner: Optional[bool], max_gap: float = DEFAULT_MAX_GAP,
                   partial: bool = False) -> dict[str, Any]:
    parsed = build_parse_result(read, event)
    source = {
        "kind": "browser-session",
        "path": meeting_pseudo_path(event),
        "file_name": f"{event.title}.teams-web",
        "sha256": content_sha(parsed),
        "fetched_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "completeness": completeness,
    }
    doc = normalize(parsed, source, max_gap=max_gap)
    meeting = doc["meeting"]
    meeting["title_from"] = "calendar"
    meeting["date"] = meeting_meta.make_date(event.start.date(), "calendar",
                                             datetime_iso=event.start.astimezone().isoformat(timespec="minutes"))
    meeting["start_time"] = event.start.strftime("%H:%M")
    meeting["end_time"] = event.end.strftime("%H:%M")
    meeting["catalog"] = meeting_meta.parse_catalog(f"{event.title}.teams-web")
    meeting["organizer_is_owner"] = organizer_is_owner
    if partial:
        meeting["partial"] = True
        doc["warnings"].insert(0, "TRANSCRIÇÃO PARCIAL: a leitura da tela não pôde ser comprovada completa")
    if organizer_is_owner is False:
        doc["warnings"].append(
            "o dono não é o organizador desta reunião: o organizador não liberou o download; "
            "a leitura da tela deve ter o aval dele")
    elif organizer_is_owner is None:
        doc["warnings"].append("não foi possível determinar quem organiza esta reunião")
    return doc


# ── browser flow ─────────────────────────────────────────────────
class TeamsCalendar:
    """Signed-in Teams web with the calendar open (one meeting at a time)."""

    def __init__(self, ctx, timeout: float, pause: Optional[float] = None,
                 notify: Optional[Callable[[str], None]] = None, warmup: Optional[float] = None):
        self.ctx = ctx
        self.timeout = timeout
        self.pause = NAV_PAUSE if pause is None else pause
        self.notify = notify or (lambda _m: None)
        env = os.environ.get("CLI_ANYTHING_TEAMS_WARMUP", "").strip()
        self.warmup = warmup if warmup is not None else (float(env) if env else WARMUP_SECONDS)
        self.started = time.monotonic()
        self.page = ctx.pages[0] if ctx.pages else ctx.new_page()
        self.frame = None
        self.month: Optional[tuple[int, int]] = None

    def _left(self) -> float:
        left = self.timeout - (time.monotonic() - self.started)
        if left <= 0:
            raise FetchTimeout(f"tempo limite de {int(self.timeout)} s esgotado")
        return left

    def _wait(self, seconds: Optional[float] = None) -> None:
        self.page.wait_for_timeout(int(_pause(seconds or self.pause) * 1000))

    def open(self) -> None:
        try:
            self.page.set_viewport_size(VIEWPORT)
        except Exception:
            pass
        self.notify("Abrindo o Teams web…")
        try:
            self.page.goto(start_url(), wait_until="domcontentloaded", timeout=min(60, self._left()) * 1000)
        except Exception as exc:
            raise UnexpectedScreen(f"não foi possível carregar o Teams ({type(exc).__name__})") from exc
        state, reading, _ = wait_for_state(self.ctx, min(60.0, self._left()))
        if state == "signed_out":
            raise SessionExpired(f"sessão do Teams expirada ou ausente; rode '{prog_name()} auth login'")
        if state != "signed_in":
            raise UnexpectedScreen("a página não chegou ao Teams com sessão ativa "
                                   "(confira com 'auth status --check --debug')")
        # Opening the calendar right after Teams loads left some events out of the
        # month grid for good (verified: the same month had 9 instead of 11 events).
        self.page.wait_for_timeout(int(self.warmup * 1000))
        self.notify("Abrindo a agenda…")
        btn = self.page.locator(f'[data-tid="{probe.CALENDAR_APP_TID}"]')
        if not btn.count():
            btn = self.page.get_by_role("button", name=probe.CALENDAR_BUTTON)
        if not btn.count():
            raise UnexpectedScreen("botão da agenda não encontrado na barra do Teams")
        probe.guarded_click(btn.first, "calendar_app")
        deadline = time.monotonic() + min(60.0, self._left())
        while time.monotonic() < deadline:
            self.page.wait_for_timeout(1500)
            fr = probe._calendar_frame(self.page)
            if fr and self._month_from_frame(fr):
                self.frame = fr
                self.month = self._month_from_frame(fr)
                self._wait()
                return
        raise UnexpectedScreen("a agenda não carregou (frame da agenda não encontrado)")

    @staticmethod
    def _month_from_frame(fr) -> Optional[tuple[int, int]]:
        try:
            labels = fr.evaluate(probe._CONTROL_LABELS_JS)
        except Exception:
            return None
        for lab in labels:
            if re.search(r"alterar o mês|change the month|change month|selecionar para", lab, re.I):
                m = MONTH_LABEL.search(lab)
                if m:
                    return int(m.group(2)), _month_number(m.group(1))
        return None

    def go_to_month(self, year: int, month: int) -> None:
        if self.month is None:
            raise UnexpectedScreen("não foi possível saber qual mês a agenda mostra")
        cy, cm = self.month
        diff = (year - cy) * 12 + (month - cm)
        for _ in range(abs(diff)):
            self._left()
            rx = PREV_BUTTON if diff < 0 else NEXT_BUTTON
            probe.guarded_click(self.frame.get_by_role("button", name=rx).first,
                                "previous" if diff < 0 else "next")
            self._wait(2.5)
        self.month = (year, month)
        now = self._month_from_frame(self.frame)
        if now and now != (year, month):
            raise UnexpectedScreen("a agenda não chegou ao mês pedido")
        self._settle()

    def _settle(self, min_wait: Optional[float] = None, empty_wait: float = 12.0,
                max_wait: float = 25.0) -> None:
        """Wait until the month grid stops changing.

        The grid renders after the month label changes; a single early reading
        can see no events at all. Require 3 equal counts, ``min_wait`` seconds,
        and up to ``empty_wait`` seconds when the month still looks empty.
        """
        min_wait = SETTLE_MIN if min_wait is None else min_wait
        empty_wait = min(empty_wait, max(min_wait * 4, 1.0))
        started = time.monotonic()
        history: list[int] = []
        while True:
            self.page.wait_for_timeout(1000)
            n = len(self.events())
            history.append(n)
            elapsed = time.monotonic() - started
            stable = len(history) >= 3 and len(set(history[-3:])) == 1
            if stable and elapsed >= min_wait and (n > 0 or elapsed >= empty_wait):
                return
            if elapsed >= max_wait:
                return

    def events(self) -> list[CalendarEvent]:
        out = []
        for lab in probe._event_labels(self.frame):
            ev = parse_event_label(lab)
            if ev:
                out.append(ev)
        return out

    def events_between(self, since: date, until: date) -> list[CalendarEvent]:
        found: dict[tuple, CalendarEvent] = {}
        y, m = since.year, since.month
        while (y, m) <= (until.year, until.month):
            self.go_to_month(y, m)
            for ev in self.events():
                if since <= ev.start.date() <= until:
                    found.setdefault((fold(ev.title), ev.start), ev)
            m += 1
            if m == 13:
                y, m = y + 1, 1
        return sorted(found.values(), key=lambda e: e.start)

    def _find_element(self, ev: CalendarEvent):
        for el in self.frame.locator("[role=button][aria-label]").all():
            try:
                pe = parse_event_label(el.get_attribute("aria-label") or "")
            except Exception:
                continue
            if pe and pe.start == ev.start and fold(ev.title) in fold(pe.title):
                return el
        return None

    def _event_element(self, ev: CalendarEvent):
        """The event's element in the grid; re-reads, then reloads the month once."""
        for attempt in range(3):
            for _ in range(5):
                el = self._find_element(ev)
                if el is not None:
                    return el
                self.page.wait_for_timeout(1000)
            if attempt < 2:  # leave the month and come back: the grid re-renders
                y, m = ev.start.year, ev.start.month
                other = (y, m + 1) if m < 12 else (y + 1, 1)
                self.go_to_month(*other)
                self.go_to_month(y, m)
        raise UnexpectedScreen("o evento sumiu da agenda durante a leitura")

    def open_card(self, ev: CalendarEvent) -> dict[str, Any]:
        """Open the event card; return organizer status and whether "View recap" exists.

        Events at the same hour sit side by side in the grid; the card's own title is
        checked so a click that opened the neighbour's card is retried.
        """
        self.go_to_month(ev.start.year, ev.start.month)
        last_err = "o cartão do evento não abriu"
        for attempt in range(3):
            el = self._event_element(ev)
            before = set(self.frame.evaluate(probe._CONTROL_LABELS_JS))
            probe.guarded_click(el, "calendar_event")
            # The card fills in over a few seconds (the recap button came ~5 s later
            # than the card itself); poll before concluding there is no recap.
            card, new, has_recap = "", [], False
            deadline = time.monotonic() + CARD_WAIT
            while time.monotonic() < deadline:
                self.page.wait_for_timeout(1000)
                card = self.frame.evaluate(
                    "() => { const d = document.querySelector('[role=dialog], .ms-Callout');"
                    " return d ? (d.innerText || '') : ''; }")
                new = [lab for lab in self.frame.evaluate(probe._CONTROL_LABELS_JS) if lab not in before]
                has_recap = self.frame.get_by_role("button", name=probe.RECAP_BUTTON).count() > 0
                if card and fold(ev.title) not in fold(card):
                    break
                if has_recap and ORGANIZER_ANY.search(card or ""):
                    break
            if card and fold(ev.title) not in fold(card):
                last_err = "o cartão aberto é de outro evento"
                self.close_card()
                continue
            return {"organizer_is_owner": organizer_status(card), "card_found": bool(card or new),
                    "recap": has_recap}
        raise UnexpectedScreen(last_err)

    def close_card(self) -> None:
        try:
            self.page.keyboard.press("Escape")
        except Exception:
            pass
        self._wait(1.0)

    def open_recap_transcript(self):
        """Click "View recap", then the Transcript tab; return the frame with the panel."""
        recap = self.frame.get_by_role("button", name=probe.RECAP_BUTTON)
        if not recap.count():
            raise NoRecap("o evento não tem recapitulação (sem gravação/transcrição disponível)")
        probe.guarded_click(recap.first, "recap_button")
        self.notify("Abrindo a recapitulação…")
        deadline = time.monotonic() + min(90.0, self._left())
        clicked = False
        while time.monotonic() < deadline:
            self.page.wait_for_timeout(2000)
            # The player keeps a second, hidden (0-height) frame with the first rows;
            # only a visible frame with rows is the panel to read.
            best = None
            for fr in self.page.frames:
                try:
                    n, h = fr.evaluate("() => [document.querySelectorAll("
                                       "'[data-transcript-entry-id][aria-posinset]').length, innerHeight]")
                except Exception:
                    continue
                if n and h > 0 and (best is None or n > best[0]):
                    best = (n, fr)
            if best:
                return best[1]
            if not clicked:
                tab = probe._click_transcript_tab(self.page)
                clicked = tab.get("clicked") or tab.get("already_selected", False)
        if not clicked:
            raise NoTranscript("a recapitulação abriu, mas não tem aba de transcrição")
        raise NoTranscript("a aba de transcrição abriu, mas o painel não trouxe falas")


def _date_window(day: Optional[date], since: Optional[date], until: Optional[date]) -> tuple[date, date]:
    if day:
        return day, day
    if not since and not until:
        raise TranscriptError("informe --date AAAA-MM-DD ou um intervalo com --since/--until")
    since = since or (until - timedelta(days=31))
    until = until or (since + timedelta(days=31))
    if since > until:
        raise TranscriptError("--since é posterior a --until")
    if (until - since).days > 186:
        raise TranscriptError("intervalo longo demais (máximo de 6 meses por busca)")
    return since, until


def list_meetings(since: date, until: date, *, check_recap: bool = True, timeout: float = 300.0,
                  headless: bool = True, notify: Optional[Callable[[str], None]] = None,
                  max_events: int = 60) -> dict[str, Any]:
    """Calendar events between two dates, with recap availability (opening each card)."""
    if since > until:
        raise TranscriptError("--since é posterior a --until")
    with chrome.open_context(headless=headless, extra_args=["--deny-permission-prompts"]) as ctx:
        # no init script here: any Playwright init script stops the Outlook calendar
        # frame from rendering events; camera/microphone stay denied by Chrome flag.
        cal = TeamsCalendar(ctx, timeout, notify=notify)
        cal.open()
        events = cal.events_between(since, until)
        rows = []
        for i, ev in enumerate(events):
            row = ev.as_dict()
            row.update(recap=None, organizer_is_owner=None)
            if check_recap and i < max_events:
                info = cal.open_card(ev)
                row.update(recap=info["recap"], organizer_is_owner=info["organizer_is_owner"])
                cal.close_card()
            rows.append(row)
    return {"since": since.isoformat(), "until": until.isoformat(), "count": len(rows),
            "recap_checked": check_recap, "recap_checked_limit": max_events, "events": rows}


def fetch_meeting(title: str, *, day: Optional[date] = None, since: Optional[date] = None,
                  until: Optional[date] = None, at: Optional[str] = None, timeout: float = 600.0,
                  headless: bool = True, allow_partial: bool = False, max_gap: float = DEFAULT_MAX_GAP,
                  notify: Optional[Callable[[str], None]] = None,
                  scroll_pause: Optional[float] = None) -> dict[str, Any]:
    """Find one meeting in the calendar and read its whole transcript from the panel."""
    if not title or len(title.strip()) < 3:
        raise TranscriptError("informe --title com pelo menos 3 caracteres")
    if at and not re.fullmatch(r"\d{1,2}:\d{2}", at):
        raise TranscriptError("--time deve ser HH:MM")
    lo, hi = _date_window(day, since, until)
    notify = notify or (lambda _m: None)
    with chrome.open_context(headless=headless, extra_args=["--deny-permission-prompts"]) as ctx:
        # no init script here: any Playwright init script stops the Outlook calendar
        # frame from rendering events; camera/microphone stay denied by Chrome flag.
        cal = TeamsCalendar(ctx, timeout, notify=notify)
        cal.open()
        events = cal.events_between(lo, hi)
        found = select_events(events, title, since=lo, until=hi, at=at)
        searched = {"title_contains": title, "since": lo.isoformat(), "until": hi.isoformat(),
                    "time": at, "events_in_window": len(events)}
        if not found:
            err = MeetingNotFound(
                f"nenhum evento com {title!r} entre {lo.isoformat()} e {hi.isoformat()}"
                + (f" perto de {at}" if at else "") + f" ({len(events)} evento(s) no período)")
            err.details = {"searched": searched}
            raise err
        if len(found) > 1:
            err = AmbiguousMeeting(
                "mais de um evento compatível; informe --date e/ou --time para escolher:\n"
                + "\n".join(f"  {e.start:%Y-%m-%d %H:%M}–{e.end:%H:%M}  {e.title}" for e in found))
            err.details = {"searched": searched, "candidates": [e.as_dict() for e in found]}
            raise err
        ev = found[0]
        notify(f"Reunião: {ev.start:%Y-%m-%d %H:%M}")
        card = cal.open_card(ev)
        if not card["recap"]:
            raise NoRecap("o evento não tem 'Exibir recapitulação' (sem gravação ou transcrição)")
        frame = cal.open_recap_transcript()
        notify("Lendo o painel de transcrição…")
        last = {"t": 0.0}

        def progress(n: int, total: Optional[int]) -> None:
            if time.monotonic() - last["t"] >= 5:
                notify(f"  {n} de {total or '?'} falas")
                last["t"] = time.monotonic()

        read = read_panel(frame, cal.page, pause=SCROLL_PAUSE if scroll_pause is None else scroll_pause,
                          timeout=max(30.0, cal._left()),
                          progress=progress)
    completeness = check_completeness(read)
    if not completeness["complete"] and not allow_partial:
        err = IncompleteTranscript(
            "a leitura não pôde ser comprovada completa; nada foi gravado "
            f"({completeness['entries_read']} de {completeness['declared_total'] or '?'} falas, "
            f"fim alcançado: {'sim' if completeness['reached_bottom'] else 'não'}, "
            f"horários em ordem: {'sim' if completeness['times_monotonic'] else 'não'}"
            + (", o painel parou de carregar" if completeness["stalled"] else "")
            + "); use --allow-partial para gravar marcado como parcial")
        err.details = {"completeness": completeness}
        raise err
    doc = build_document(read, ev, completeness, card["organizer_is_owner"], max_gap=max_gap,
                         partial=not completeness["complete"])
    return {"doc": doc, "event": ev, "completeness": completeness,
            "organizer_is_owner": card["organizer_is_owner"]}

