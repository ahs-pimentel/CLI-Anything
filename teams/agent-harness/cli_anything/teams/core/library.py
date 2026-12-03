"""The library: normalized transcripts kept in ``$CLI_ANYTHING_TEAMS_HOME/transcripts``.

- :func:`import_into_library` imports one raw file without duplicating it
  (status ``imported`` / ``updated`` / ``kept``).
- :func:`collect_sources` expands files and folders for batch import.
- :func:`list_entries` + :func:`filter_entries` back ``transcript list``.
- :func:`search` backs ``transcript search``.

Only ``*.json`` files directly inside the library folder are read. Transcripts
written elsewhere with ``import -o`` are not part of the library.
"""

from __future__ import annotations

import os
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Iterable, Optional

from cli_anything.teams.core import meeting_meta, session, textsearch
from cli_anything.teams.core import transcript as tr_mod
from cli_anything.teams.core.model import SCHEMA_VERSION, TranscriptError
from cli_anything.teams.core.normalizer import DEFAULT_MAX_GAP

STATUS_LABELS = {"imported": "importado", "updated": "atualizado", "kept": "mantido",
                 "failed": "erro"}


def library_dir() -> str:
    return os.path.join(session.state_dir(), "transcripts")


def entry_id(path: str) -> str:
    """Library id = file name of the normalized JSON without ``.json``."""
    return os.path.splitext(os.path.basename(path))[0]


def resolve_id(ref: str) -> Optional[str]:
    """Path of the library transcript whose id is ``ref`` (``None`` if absent).

    ``ref`` is compared in NFC and NFD. Failing an exact match, a single entry
    whose id has the same letters and digits (accents, case and separators
    ignored) is accepted, so ids generated from decomposed names by older
    versions (``Previsa_o``) are found by their accented form and vice versa.
    """
    if not ref or os.sep in ref:
        return None
    stem = ref[:-5] if ref.endswith(".json") else ref
    directory = library_dir()
    for form in dict.fromkeys((textsearch.nfc(stem), stem, unicodedata.normalize("NFD", stem))):
        candidate = os.path.join(directory, f"{form}.json")
        if os.path.isfile(candidate):
            return candidate
    if not os.path.isdir(directory):
        return None
    key = textsearch.loose_key(stem)
    matches = [os.path.join(directory, n) for n in sorted(os.listdir(directory))
               if n.endswith(".json") and key and textsearch.loose_key(n[:-5]) == key]
    return matches[0] if len(matches) == 1 else None


# ── reading the library ──────────────────────────────────────────
@dataclass
class LoadedLibrary:
    docs: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    skipped: list[dict[str, str]] = field(default_factory=list)


def load_library(directory: Optional[str] = None) -> LoadedLibrary:
    """Load every normalized transcript in the library folder (v1 upgraded in memory)."""
    directory = directory or library_dir()
    lib = LoadedLibrary()
    if not os.path.isdir(directory):
        return lib
    for name in sorted(os.listdir(directory)):
        if not name.endswith(".json") or name.startswith("."):
            continue
        path = os.path.join(directory, name)
        if not os.path.isfile(path):
            continue
        try:
            lib.docs.append((path, tr_mod.load_document(path)))
        except TranscriptError as exc:
            lib.skipped.append({"path": path, "reason": str(exc)})
    return lib


def summarize(path: str, doc: dict[str, Any]) -> dict[str, Any]:
    """One library entry, as shown by ``transcript list``."""
    meeting = doc.get("meeting", {})
    catalog = meeting.get("catalog") or meeting_meta.parse_catalog(None)
    stats = doc["stats"]
    return {
        "id": entry_id(path),
        "path": path,
        "title": textsearch.nfc(meeting.get("title")),
        "client": textsearch.nfc(catalog.get("client")),
        "project": textsearch.nfc(catalog.get("project")),
        "subject": textsearch.nfc(catalog.get("subject")),
        "date": meeting.get("date"),
        "duration_seconds": stats["duration_seconds"],
        "utterance_count": len(doc["blocks"]),
        "segment_count": stats["segment_count"],
        "speaker_count": stats["speaker_count"],
        "speakers": [s["display_name"] for s in doc["speakers"] if s["name"] is not None],
        "source_file": doc["source"].get("file_name"),
        "source_path": doc["source"].get("path"),
        "format": doc["source"].get("format"),
        "imported_at": doc.get("imported_at"),
        "stored_schema_version": doc.get("migrated_from_schema_version",
                                         doc.get("schema_version")),
    }


def _sort_key(entry: dict[str, Any]) -> tuple:
    value = (entry.get("date") or {}).get("value")
    # dated first (newest first), then undated; ties by title
    return (value is None, "" if value is None else _neg_date(value),
            textsearch.fold(entry.get("title") or ""))


def _neg_date(value: str) -> str:
    """Invert ``YYYY-MM-DD`` so that ascending sort gives newest first."""
    return "".join(chr(ord("9") - ord(c) + ord("0")) if c.isdigit() else c for c in value)


@dataclass
class Filters:
    meeting: Optional[str] = None
    client: Optional[str] = None
    project: Optional[str] = None
    speakers: tuple[str, ...] = ()
    since: Optional[date] = None
    until: Optional[date] = None

    def date_active(self) -> bool:
        return self.since is not None or self.until is not None

    def as_dict(self) -> dict[str, Any]:
        return {
            "meeting": self.meeting, "client": self.client, "project": self.project,
            "speaker": list(self.speakers),
            "since": self.since.isoformat() if self.since else None,
            "until": self.until.isoformat() if self.until else None,
        }


def _speaker_matches(names: Iterable[Optional[str]], wanted: tuple[str, ...]) -> bool:
    if not wanted:
        return True
    return any(textsearch.contains(w, n) for w in wanted for n in names if n)


def _meeting_text(entry: dict[str, Any]) -> str:
    parts = [entry.get("title"), entry.get("source_file"), entry.get("client"),
             entry.get("project"), entry.get("subject")]
    return " ".join(p for p in parts if p)


def entry_passes(entry: dict[str, Any], f: Filters, *, check_speakers: bool = True) -> tuple[bool, str]:
    """``(passes, reason)``; reason ``"no_date"`` marks exclusions by unknown date."""
    if f.meeting and not textsearch.contains(f.meeting, _meeting_text(entry)):
        return False, "meeting"
    if f.client and not textsearch.contains(f.client, entry.get("client")):
        return False, "client"
    if f.project and not textsearch.contains(f.project, entry.get("project")):
        return False, "project"
    if check_speakers and not _speaker_matches(entry.get("speakers", []), f.speakers):
        return False, "speaker"
    if f.date_active():
        value = (entry.get("date") or {}).get("value")
        if not value:
            return False, "no_date"
        d = date.fromisoformat(value)
        if (f.since and d < f.since) or (f.until and d > f.until):
            return False, "date"
    return True, ""


def list_entries(f: Optional[Filters] = None) -> dict[str, Any]:
    """Entries of the library that pass ``f``, newest first."""
    f = f or Filters()
    lib = load_library()
    entries, no_date = [], 0
    for path, doc in lib.docs:
        entry = summarize(path, doc)
        ok, reason = entry_passes(entry, f)
        if ok:
            entries.append(entry)
        elif reason == "no_date":
            no_date += 1
    entries.sort(key=_sort_key)
    return {
        "library": library_dir(),
        "total_in_library": len(lib.docs),
        "count": len(entries),
        "filters": f.as_dict(),
        "excluded_without_date": no_date,
        "skipped": lib.skipped,
        "transcripts": entries,
    }


# ── search ───────────────────────────────────────────────────────
def _segment_time(doc: dict[str, Any], block: dict[str, Any], char_pos: int) -> float:
    """Start time of the segment of ``block`` containing ``char_pos`` of its text."""
    segments = doc.get("segments") or []
    offset = 0
    for idx in block.get("segment_indexes", []):
        if idx >= len(segments):
            break
        text = segments[idx]["text"]
        if char_pos < offset + len(text) + 1:  # +1 for the joining space
            return segments[idx]["start"]
        offset += len(text) + 1
    return block["start"]


def _block_view(block: dict[str, Any]) -> dict[str, Any]:
    return {
        "index": block["index"],
        "start": block["start"],
        "end": block["end"],
        "speaker": block.get("speaker"),
        "display_name": block.get("display_name"),
        "text": block["text"],
    }


def search(query: str, f: Optional[Filters] = None, *, regex: bool = False,
           context: int = 0, limit: Optional[int] = 100) -> dict[str, Any]:
    """Find ``query`` in the utterances (blocks) of every library transcript.

    ``f.speakers`` filters the speaker *of the matching utterance*. ``context``
    adds up to N utterances before and after each hit, from the same meeting.
    ``limit`` caps the returned hits; ``total_hits`` always has the full count.
    """
    if context < 0:
        raise TranscriptError("--context não pode ser negativo")
    if limit is not None and limit < 1:
        raise TranscriptError("--limit deve ser pelo menos 1")
    f = f or Filters()
    pattern = textsearch.compile_query(query, regex=regex)
    lib = load_library()
    meetings: list[dict[str, Any]] = []
    total_hits = total_occurrences = searched = no_date = 0
    for path, doc in lib.docs:
        entry = summarize(path, doc)
        ok, reason = entry_passes(entry, f, check_speakers=False)
        if not ok:
            no_date += reason == "no_date"
            continue
        searched += 1
        blocks = doc["blocks"]
        hits = []
        for pos, block in enumerate(blocks):
            if f.speakers and not _speaker_matches(
                    (block.get("display_name"), block.get("speaker")), f.speakers):
                continue
            spans = textsearch.find_spans(pattern, block["text"])
            if not spans:
                continue
            total_hits += 1
            total_occurrences += len(spans)
            hit = _block_view(block)
            hit["time"] = _segment_time(doc, block, spans[0][0])
            hit["matches"] = [{"start": s, "end": e, "text": block["text"][s:e],
                               "time": _segment_time(doc, block, s)} for s, e in spans]
            if context:
                hit["context_before"] = [_block_view(b) for b in blocks[max(0, pos - context):pos]]
                hit["context_after"] = [_block_view(b) for b in blocks[pos + 1:pos + 1 + context]]
            hits.append(hit)
        if hits:
            meetings.append({"meeting": entry, "hits": hits})
    meetings.sort(key=lambda m: _sort_key(m["meeting"]))
    returned = 0
    truncated = False
    if limit is not None:
        for m in meetings:
            room = limit - returned
            if room <= 0:
                m["hits"] = []
                truncated = True
                continue
            if len(m["hits"]) > room:
                m["hits"] = m["hits"][:room]
                truncated = True
            returned += len(m["hits"])
        meetings = [m for m in meetings if m["hits"]]
    else:
        returned = total_hits
    return {
        "query": query,
        "regex": regex,
        "context": context,
        "filters": f.as_dict(),
        "library": library_dir(),
        "searched_transcripts": searched,
        "excluded_without_date": no_date,
        "total_hits": total_hits,
        "total_occurrences": total_occurrences,
        "returned_hits": returned,
        "truncated": truncated,
        "meeting_count": len(meetings),
        "skipped": lib.skipped,
        "results": meetings,
    }


# ── import ───────────────────────────────────────────────────────
def collect_sources(paths: Iterable[str], recursive: bool = False) -> tuple[list[str], list[dict[str, str]]]:
    """Expand files and folders into raw transcript files.

    Returns ``(files, errors)``. Folders contribute their ``.vtt``/``.docx`` files
    (hidden files skipped; subfolders only with ``recursive``). Explicit files are
    kept as given so that unsupported ones produce a per-file error.
    """
    files: list[str] = []
    errors: list[dict[str, str]] = []
    seen: set[str] = set()

    def _add(p: str) -> None:
        ap = os.path.abspath(p)
        if ap not in seen:
            seen.add(ap)
            files.append(p)

    for p in paths:
        if os.path.isdir(p):
            found = []
            if recursive:
                for root, dirs, names in os.walk(p):
                    dirs[:] = sorted(d for d in dirs if not d.startswith("."))
                    found.extend(os.path.join(root, n) for n in names)
            else:
                found = [os.path.join(p, n) for n in os.listdir(p)]
            found = sorted(
                x for x in found
                if os.path.isfile(x) and not os.path.basename(x).startswith(".")
                and os.path.splitext(x)[1].lower() in tr_mod.RAW_EXTENSIONS
            )
            if not found:
                errors.append({"file": p, "error": "pasta sem arquivos .vtt ou .docx"
                               + ("" if recursive else " (use --recursive para subpastas)")})
            for x in found:
                _add(x)
        else:
            _add(p)
    return files, errors


def _find_existing(sha: str, abs_path: str) -> tuple[Optional[str], Optional[dict[str, Any]], str]:
    """Library transcript of the same content, else of the same source path."""
    lib = load_library()
    by_path = None
    for path, doc in lib.docs:
        src = doc.get("source", {})
        if src.get("sha256") == sha:
            return path, doc, "same_content"
        if by_path is None and textsearch.nfc(src.get("path")) == textsearch.nfc(abs_path):
            by_path = (path, doc)
    if by_path:
        return by_path[0], by_path[1], "same_path"
    return None, None, ""


def _free_path(path: str) -> str:
    if not os.path.exists(path):
        return path
    stem, ext = os.path.splitext(path)
    n = 2
    while os.path.exists(f"{stem}-{n}{ext}"):
        n += 1
    return f"{stem}-{n}{ext}"


def import_into_library(file: str, *, max_gap: Optional[float] = None,
                        meeting_date: Optional[date] = None, force: bool = False,
                        output: Optional[str] = None) -> dict[str, Any]:
    """Import ``file`` without duplicating it. Returns the document and a status.

    - same content already in the library → ``kept`` (nothing written) unless the
      stored copy is an older schema, ``--max-gap`` or ``--date`` differ from what
      is stored, or ``force`` is set → ``updated`` in place;
    - same source path with new content → ``updated`` in place;
    - otherwise → ``imported`` at the default path (``-2``, ``-3``… when another
      meeting already uses that name).

    Without ``max_gap`` an existing entry keeps its pause limit (new ones use the
    default). A manual date already stored is kept when no new ``meeting_date``
    is given. With ``output`` the library is not consulted: the file is written there.
    """
    if output:
        doc = tr_mod.import_file(file, max_gap=DEFAULT_MAX_GAP if max_gap is None else max_gap,
                                 meeting_date=meeting_date)
        existed = os.path.exists(output)
        path = tr_mod.save_document(doc, output)
        return {"doc": doc, "path": path, "status": "updated" if existed else "imported",
                "reason": "arquivo de saída já existia" if existed else ""}

    existing_path = existing = None
    how = ""
    if os.path.isfile(file):
        existing_path, existing, how = _find_existing(tr_mod._sha256(file), os.path.abspath(file))
    if max_gap is None:
        max_gap = (existing or {}).get("grouping", {}).get("max_gap_seconds", DEFAULT_MAX_GAP)
    doc = tr_mod.import_file(file, max_gap=max_gap, meeting_date=meeting_date)

    if existing is not None:
        old_date = existing.get("meeting", {}).get("date") or {}
        new_date = doc["meeting"]["date"]
        if meeting_date is None and old_date.get("source") == "manual":
            doc["meeting"]["date"] = new_date = old_date
        reasons = []
        if how == "same_path":
            reasons.append("o conteúdo do arquivo de origem mudou")
        if existing.get("migrated_from_schema_version", existing.get("schema_version")) != SCHEMA_VERSION:
            reasons.append("esquema antigo convertido para v%d" % SCHEMA_VERSION)
        if existing.get("grouping", {}).get("max_gap_seconds") != max_gap:
            reasons.append("outro limite de pausa (--max-gap)")
        if meeting_date is not None and (old_date.get("value"), old_date.get("source")) != (
                new_date["value"], new_date["source"]):
            reasons.append("data informada na importação")
        note = ""
        if how == "same_content" and existing.get("source", {}).get("path") != doc["source"]["path"]:
            note = f"mesmo conteúdo já importado de {existing.get('source', {}).get('file_name')}"
        if not reasons and not force:
            return {"doc": existing, "path": existing_path, "status": "kept",
                    "reason": note or "mesmo conteúdo já importado"}
        if not reasons:
            reasons.append("--force")
        doc["first_imported_at"] = existing.get("first_imported_at", existing.get("imported_at"))
        path = tr_mod.save_document(doc, existing_path)
        return {"doc": doc, "path": path, "status": "updated",
                "reason": "; ".join(r for r in reasons + [note] if r)}

    target = _free_path(session.default_output_path(file))
    path = tr_mod.save_document(doc, target)
    return {"doc": doc, "path": path, "status": "imported", "reason": ""}


def store_document(doc: dict[str, Any], name_hint: str, force: bool = False) -> dict[str, Any]:
    """Store an already-normalized document (e.g. read from Teams web) without duplicating it.

    Identity: ``source.sha256`` (content) then ``source.path`` (a stable pseudo-path
    for the meeting). Same content → ``kept``; same meeting with other content →
    ``updated`` in place; otherwise ``imported`` under ``name_hint``.
    """
    existing_path, existing, how = _find_existing(doc["source"]["sha256"], doc["source"]["path"])
    if existing is not None:
        if how == "same_content" and not force and \
                existing.get("migrated_from_schema_version", existing.get("schema_version")) == SCHEMA_VERSION:
            return {"doc": existing, "path": existing_path, "status": "kept",
                    "reason": "mesma transcrição já está na biblioteca"}
        doc["first_imported_at"] = existing.get("first_imported_at", existing.get("imported_at"))
        path = tr_mod.save_document(doc, existing_path)
        reason = "--force" if how == "same_content" else "a transcrição desta reunião mudou desde a última leitura"
        return {"doc": doc, "path": path, "status": "updated", "reason": reason}
    target = _free_path(session.default_output_path(name_hint))
    path = tr_mod.save_document(doc, target)
    return {"doc": doc, "path": path, "status": "imported", "reason": ""}
