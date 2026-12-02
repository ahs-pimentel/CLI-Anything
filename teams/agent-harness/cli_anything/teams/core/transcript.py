"""Import, load and save normalized transcripts; build ``info`` summaries."""

from __future__ import annotations

import hashlib
import json
import os
import unicodedata
from datetime import date
from typing import Any, Optional

from cli_anything.teams.core.docx_parser import parse_docx_file
from cli_anything.teams.core import meeting_meta, secure_fs, session
from cli_anything.teams.core.model import (
    SCHEMA, SCHEMA_VERSION, SUPPORTED_SCHEMA_VERSIONS, ParseResult, TranscriptError,
)
from cli_anything.teams.core.normalizer import DEFAULT_MAX_GAP, normalize, regroup
from cli_anything.teams.core.vtt_parser import parse_vtt_file

PARSERS = {".vtt": parse_vtt_file, ".docx": parse_docx_file}
RAW_EXTENSIONS = tuple(PARSERS)


def _sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_file(path: str) -> ParseResult:
    """Pick the parser by extension and parse ``path``."""
    if not os.path.isfile(path):
        raise TranscriptError(f"arquivo não encontrado: {path}")
    ext = os.path.splitext(path)[1].lower()
    parser = PARSERS.get(ext)
    if parser is None:
        raise TranscriptError(
            f"extensão não suportada: {ext or '(nenhuma)'}; use um .vtt ou .docx exportado do Teams"
        )
    if os.path.getsize(path) == 0:
        raise TranscriptError(f"arquivo vazio: {path}")
    return parser(path)


def import_file(path: str, max_gap: float = DEFAULT_MAX_GAP,
                meeting_date: Optional[date] = None) -> dict[str, Any]:
    """Parse a raw Teams file and return the normalized document.

    ``meeting_date`` (from ``--date``) overrides the date found in the file or
    estimated from its modification time (see :mod:`meeting_meta`).
    """
    parsed = parse_file(path)
    source = {
        "kind": "file",
        "path": os.path.abspath(path),
        "file_name": os.path.basename(path),
        "sha256": _sha256(path),
        "size_bytes": os.path.getsize(path),
        "mtime": meeting_meta.file_mtime(path),
    }
    doc = normalize(parsed, source, max_gap=max_gap)
    if not doc["meeting"].get("title"):
        doc["meeting"]["title"] = unicodedata.normalize(
            "NFC", os.path.splitext(os.path.basename(path))[0]).strip()
        doc["meeting"]["title_from"] = "file_name"
    return meeting_meta.enrich(doc, meeting_date)


def validate_document(doc: Any, where: str = "") -> dict[str, Any]:
    """Check a loaded JSON object is a normalized transcript of a supported version."""
    if not isinstance(doc, dict) or doc.get("schema") != SCHEMA:
        raise TranscriptError(f"{where}: não é uma transcrição normalizada (esquema '{SCHEMA}')")
    if doc.get("schema_version") not in SUPPORTED_SCHEMA_VERSIONS:
        raise TranscriptError(
            f"{where}: versão de esquema {doc.get('schema_version')} não suportada "
            f"(esta versão lê {', '.join(map(str, SUPPORTED_SCHEMA_VERSIONS))}; atual {SCHEMA_VERSION})"
        )
    for key in ("source", "stats", "speakers", "blocks", "segments"):
        if key not in doc:
            raise TranscriptError(f"{where}: transcrição normalizada sem o campo '{key}'")
    return doc


def save_document(doc: dict[str, Any], path: str) -> str:
    """Write the normalized document as UTF-8 JSON. Returns the absolute path."""
    path = os.path.abspath(path)
    root = session.state_dir()
    private = secure_fs.is_inside(path, root)
    if private:
        session.secure_state_dir(create=True)
        secure_fs.private_parent(path, root)
    else:
        os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.tmp"
    with (secure_fs.open_private(tmp) if private else open(tmp, "w", encoding="utf-8")) as f:
        json.dump(doc, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, path)
    return path


def load_document(path: str) -> dict[str, Any]:
    """Load a normalized JSON transcript (v1 is upgraded in memory, not on disk)."""
    if not os.path.isfile(path):
        raise TranscriptError(f"arquivo não encontrado: {path}")
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise TranscriptError(f"{path}: JSON inválido ({exc})") from exc
    return meeting_meta.upgrade_document(validate_document(doc, path))


def load_any(path: str, max_gap: Optional[float] = None) -> dict[str, Any]:
    """Load a normalized ``.json`` or import a raw ``.vtt``/``.docx`` on the fly.

    When ``max_gap`` is given the blocks are regrouped with that limit.
    """
    ext = os.path.splitext(path)[1].lower()
    if ext in RAW_EXTENSIONS:
        return import_file(path, max_gap=DEFAULT_MAX_GAP if max_gap is None else max_gap)
    doc = load_document(path)
    if max_gap is not None and max_gap != doc.get("grouping", {}).get("max_gap_seconds"):
        doc = regroup(doc, max_gap)
    return doc


def info(doc: dict[str, Any]) -> dict[str, Any]:
    """Compact summary for ``transcript info``."""
    stats = doc["stats"]
    return {
        "title": doc.get("meeting", {}).get("title"),
        "meeting": doc.get("meeting", {}),
        "date": doc.get("meeting", {}).get("date"),
        "catalog": doc.get("meeting", {}).get("catalog"),
        "source": doc["source"],
        "language": doc.get("language"),
        "start": stats["start"],
        "end": stats["end"],
        "duration_seconds": stats["duration_seconds"],
        "times_relative_to": stats.get("times_relative_to"),
        "segment_count": stats["segment_count"],
        "block_count": len(doc["blocks"]),
        "speaker_count": stats["speaker_count"],
        "speakers": [s["display_name"] for s in doc["speakers"] if s["name"] is not None],
        "unknown_speaker_segments": stats.get("unknown_speaker_segments", 0),
        "overlapping_segments": stats.get("overlapping_segments", 0),
        "grouping": doc.get("grouping"),
        "warnings": doc.get("warnings", []),
    }


def speakers(doc: dict[str, Any]) -> list[dict[str, Any]]:
    """Speaker list for ``transcript speakers``."""
    return [dict(s) for s in doc["speakers"]]
