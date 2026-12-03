"""Meeting metadata that the transcript itself does not carry: date and catalog.

Date (``meeting.date``)
    A Teams ``.vtt`` has no date. Sources, in order of preference:

    1. ``manual``: ``--date YYYY-MM-DD`` given at import. Not estimated.
    2. ``transcript``: the date line at the top of a modern ``.docx``, when it
       parses unambiguously. Not estimated.
    3. ``source_mtime``: the modification date of the source file, recorded at
       import. **Estimated**: it is usually the download date, not the meeting
       date (copying a file without ``-p`` also changes it).

    Without any of these the date is unknown (``date: null``); nothing is guessed.

Catalog (``meeting.catalog``)
    File names that follow ``[Client] - Project - Subject.ext`` give client,
    project and subject. Spaces around ``]`` and ``-`` may vary and the client
    may change case (``[ACME_X]-``). A hyphen with no space on either side
    (``Metro-DF``) never separates fields. When the name does not follow the
    pattern every field is ``None``: nothing is guessed.

Schema
    Version 2 adds ``meeting.date``, ``meeting.catalog`` and ``source.mtime``.
    Version 1 documents are upgraded in memory by :func:`upgrade_document`; the
    file on disk is only rewritten when the transcript is imported again.
"""

from __future__ import annotations

import hashlib
import os
import re
from datetime import date, datetime
from typing import Any, Optional

from cli_anything.teams.core.model import TranscriptError
from cli_anything.teams.core.textsearch import fold, fold_key, nfc

DATE_SOURCES = ("manual", "calendar", "transcript", "source_mtime")
DATE_SOURCE_LABELS = {
    "manual": "informada na importação",
    "calendar": "da agenda do Teams (início do evento)",
    "transcript": "lida do cabeçalho da transcrição",
    "source_mtime": "estimada pela data de modificação do arquivo de origem",
    None: "desconhecida",
}

# [Client] - Project - Subject   (separator between project and subject needs
# whitespace on at least one side of the hyphen)
_CATALOG = re.compile(
    r"^\s*\[\s*(?P<client>[^\[\]]*?)\s*\]\s*-\s*(?P<project>.+?)"
    r"(?:\s+-\s*|\s*-\s+)(?P<subject>.+?)\s*$"
)

_MONTHS = {
    "janeiro": 1, "fevereiro": 2, "marco": 3, "abril": 4, "maio": 5, "junho": 6,
    "julho": 7, "agosto": 8, "setembro": 9, "outubro": 10, "novembro": 11, "dezembro": 12,
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6,
    "july": 7, "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
}
_MONTH_ABBR = {k[:3]: v for k, v in _MONTHS.items()}
_ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_SLASH = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b")
_PT_LONG = re.compile(r"\b(\d{1,2})\s+de\s+([a-z]+)\.?\s+de\s+(\d{4})\b")
_EN_LONG = re.compile(r"\b([a-z]+)\.?\s+(\d{1,2}),?\s+(\d{4})\b")
_DAY_MONTH = re.compile(r"\b(\d{1,2})\s+([a-z]+)\.?,?\s+(\d{4})\b")


# ── catalog ──────────────────────────────────────────────────────
def parse_catalog(file_name: Optional[str]) -> dict[str, Any]:
    """Client, project and subject from a ``[Client] - Project - Subject`` file name."""
    empty = {"client": None, "project": None, "subject": None, "client_key": None,
             "from": None}
    if not file_name:
        return empty
    stem = nfc(os.path.splitext(os.path.basename(file_name))[0])
    m = _CATALOG.match(stem)
    if not m:
        return empty
    client, project, subject = (re.sub(r"\s+", " ", m.group(g)).strip()
                                for g in ("client", "project", "subject"))
    if not client or not project or not subject:
        return empty
    return {"client": client, "project": project, "subject": subject,
            "client_key": fold_key(client), "from": "file_name"}


# ── date ─────────────────────────────────────────────────────────
def parse_date_arg(text: str) -> date:
    """Parse the ``--date``/``--since``/``--until`` argument (``YYYY-MM-DD``)."""
    try:
        return date.fromisoformat(text.strip())
    except (ValueError, AttributeError) as exc:
        raise TranscriptError(f"data inválida: {text!r}; use o formato AAAA-MM-DD") from exc


def _month(name: str) -> Optional[int]:
    name = fold(name)
    return _MONTHS.get(name) or _MONTH_ABBR.get(name[:3]) if len(name) >= 3 else None


def _safe_date(y: int, m: Optional[int], d: int) -> Optional[date]:
    if not m:
        return None
    try:
        return date(y, m, d)
    except ValueError:
        return None


def parse_date_text(text: Optional[str]) -> Optional[date]:
    """Read a date from a transcript header line; ``None`` when absent or ambiguous.

    ``03/04/2026`` is ambiguous (pt-BR day first, en-US month first) and is not
    used; ``25/04/2026`` or ``4/25/2026`` is.
    """
    if not text:
        return None
    t = fold(text)
    m = _ISO.search(t)
    if m:
        return _safe_date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    m = _PT_LONG.search(t)
    if m:
        return _safe_date(int(m.group(3)), _month(m.group(2)), int(m.group(1)))
    m = _EN_LONG.search(t)
    if m and _month(m.group(1)):
        return _safe_date(int(m.group(3)), _month(m.group(1)), int(m.group(2)))
    m = _DAY_MONTH.search(t)
    if m and _month(m.group(2)):
        return _safe_date(int(m.group(3)), _month(m.group(2)), int(m.group(1)))
    m = _SLASH.search(t)
    if m:
        a, b, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if a > 12 >= b:
            return _safe_date(y, b, a)
        if b > 12 >= a:
            return _safe_date(y, a, b)
        if a == b:
            return _safe_date(y, a, b)
    return None


def file_mtime(path: str) -> Optional[str]:
    """Local modification time of ``path`` as ISO 8601 with offset, or ``None``."""
    try:
        ts = os.path.getmtime(path)
    except OSError:
        return None
    return datetime.fromtimestamp(ts).astimezone().isoformat(timespec="seconds")


def make_date(value: Optional[date], source: Optional[str], *,
              datetime_iso: Optional[str] = None) -> dict[str, Any]:
    """Build the ``meeting.date`` object."""
    return {
        "value": value.isoformat() if value else None,
        "datetime": datetime_iso,
        "source": source if value else None,
        "estimated": bool(value) and source == "source_mtime",
    }


def resolve_date(meeting: dict[str, Any], source_mtime: Optional[str],
                 manual: Optional[date] = None) -> dict[str, Any]:
    """Pick the meeting date following the order in the module docstring."""
    if manual is not None:
        return make_date(manual, "manual")
    from_header = parse_date_text(meeting.get("date_text"))
    if from_header is not None:
        return make_date(from_header, "transcript")
    if source_mtime:
        return make_date(datetime.fromisoformat(source_mtime).date(), "source_mtime",
                         datetime_iso=source_mtime)
    return make_date(None, None)


def date_label(meeting_date: Optional[dict[str, Any]]) -> str:
    """Short rendering for tables: ``2026-11-27``, ``~2026-11-27`` or ``sem data``."""
    if not meeting_date or not meeting_date.get("value"):
        return "sem data"
    prefix = "~" if meeting_date.get("estimated") else ""
    return prefix + meeting_date["value"]


# ── enrichment / upgrade ─────────────────────────────────────────
def enrich(doc: dict[str, Any], manual_date: Optional[date] = None) -> dict[str, Any]:
    """Add the v2 fields to a freshly imported document (in place)."""
    src = doc["source"]
    if src.get("path") and "mtime" not in src:
        src["mtime"] = file_mtime(src["path"])
    meeting = doc.setdefault("meeting", {})
    meeting["date"] = resolve_date(meeting, src.get("mtime"), manual_date)
    meeting["catalog"] = parse_catalog(src.get("file_name"))
    return doc


def _sha256(path: str) -> Optional[str]:
    h = hashlib.sha256()
    try:
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
    except OSError:
        return None
    return h.hexdigest()


def upgrade_document(doc: dict[str, Any]) -> dict[str, Any]:
    """Return ``doc`` with the v2 fields, deriving them for a v1 document.

    For v1 the date can only come from the source file if it still exists with
    the same content (same ``sha256``); otherwise the date stays unknown.
    """
    if doc.get("schema_version", 1) >= 2:
        return doc
    new = dict(doc)
    src = dict(doc.get("source", {}))
    meeting = dict(doc.get("meeting", {}))
    mtime = None
    path = src.get("path")
    if path and os.path.isfile(path) and src.get("sha256") and _sha256(path) == src["sha256"]:
        mtime = file_mtime(path)
    meeting["date"] = resolve_date(meeting, mtime)
    meeting["catalog"] = parse_catalog(src.get("file_name"))
    new["source"] = src
    new["meeting"] = meeting
    new["migrated_from_schema_version"] = doc.get("schema_version", 1)
    return new
