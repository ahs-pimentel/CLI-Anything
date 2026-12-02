"""Turn parser segments into the normalized transcript document.

Grouping rule (``group_segments``): segments are sorted by start time (stable)
and a segment joins the current (last) block when it has the same speaker and the
pause between the block end and the segment start is at most ``max_gap``
seconds (default :data:`DEFAULT_MAX_GAP`). Overlap (negative pause) counts as
no pause.

Independently of that, a segment carrying a Teams utterance key
(``<guid>/<n>``) already seen in a block is appended to *that* block, no
matter the pause and even when another person's overlapping interjection was
placed in between: Teams says the pieces are one utterance. The interjection
stays as its own block right after.

Anything else (another speaker, a longer pause) starts a new block.
"""

from __future__ import annotations

import re
from collections import OrderedDict
from datetime import datetime, timezone
from typing import Any, Optional

from cli_anything.teams.core.model import (
    SCHEMA, SCHEMA_VERSION, ParseResult, Segment, TranscriptError,
)

DEFAULT_MAX_GAP = 5.0
UNKNOWN_SPEAKER_LABEL = "(falante não identificado)"

_SUFFIX = re.compile(r"\s+-\s+\d+\s*$")

_STOPWORDS = {
    "pt": {"de", "que", "não", "o", "a", "é", "um", "uma", "para", "com", "os", "as", "se",
           "na", "no", "mas", "você", "isso", "então", "está", "eu", "do", "da", "em", "vai",
           "também", "já", "aqui", "tá", "ele", "ela", "porque", "quando", "muito", "agora"},
    "en": {"the", "and", "is", "you", "that", "it", "to", "of", "we", "this", "in", "for",
           "have", "be", "are", "so", "not", "with", "on", "what", "can", "just", "they", "i"},
    "es": {"el", "que", "de", "y", "la", "los", "es", "en", "un", "una", "por", "con", "pero",
           "usted", "está", "esto", "entonces", "muy", "yo", "lo", "las", "sí", "también"},
}


def display_name(name: Optional[str]) -> Optional[str]:
    """Strip a trailing registration/extension suffix (``"Ana Lima - 1234"`` -> ``"Ana Lima"``)."""
    if name is None:
        return None
    cleaned = _SUFFIX.sub("", name).strip()
    return cleaned or name


def sort_segments(segments: list[Segment]) -> tuple[list[Segment], int]:
    """Stable sort by start time. Returns the sorted list and how many were out of order."""
    out_of_order = sum(1 for a, b in zip(segments, segments[1:]) if b.start < a.start)
    if not out_of_order:
        return list(segments), 0
    return sorted(segments, key=lambda s: s.start), out_of_order


def group_segments(segments: list[Segment], max_gap: float = DEFAULT_MAX_GAP) -> list[dict[str, Any]]:
    """Group sorted segments into speaker blocks (see module docstring)."""
    if max_gap < 0:
        raise TranscriptError("o limite de pausa (--max-gap) não pode ser negativo")
    blocks: list[dict[str, Any]] = []
    by_key: dict[str, dict[str, Any]] = {}
    cur: Optional[dict[str, Any]] = None

    def _append(block: dict[str, Any], idx: int, seg: Segment) -> None:
        block["texts"].append(seg.text)
        block["end"] = max(block["end"], seg.end)
        block["segment_indexes"].append(idx)
        block["end_estimated"] = block["end_estimated"] or seg.end_estimated
        if seg.utterance_key and seg.utterance_key not in block["utterance_keys"]:
            block["utterance_keys"].append(seg.utterance_key)
            by_key[seg.utterance_key] = block

    for idx, seg in enumerate(segments):
        owner = by_key.get(seg.utterance_key) if seg.utterance_key else None
        if owner is not None and owner["speaker"] == seg.speaker:
            _append(owner, idx, seg)
            continue
        if cur is not None and seg.speaker == cur["speaker"] and seg.start - cur["end"] <= max_gap:
            _append(cur, idx, seg)
            continue
        cur = {
            "speaker": seg.speaker,
            "start": seg.start,
            "end": seg.end,
            "texts": [seg.text],
            "segment_indexes": [idx],
            "utterance_keys": [],
            "end_estimated": seg.end_estimated,
        }
        if seg.utterance_key:
            cur["utterance_keys"].append(seg.utterance_key)
            by_key[seg.utterance_key] = cur
        blocks.append(cur)

    out = []
    for n, b in enumerate(blocks, start=1):
        out.append({
            "index": n,
            "speaker": b["speaker"],
            "display_name": display_name(b["speaker"]),
            "start": round(b["start"], 3),
            "end": round(b["end"], 3),
            "end_estimated": b["end_estimated"],
            "text": " ".join(b["texts"]),
            "segment_count": len(b["segment_indexes"]),
            "segment_indexes": b["segment_indexes"],
        })
    return out


def _union_seconds(intervals: list[tuple[float, float]]) -> float:
    total = 0.0
    cur_s = cur_e = None
    for s, e in sorted(intervals):
        if cur_e is None or s > cur_e:
            if cur_e is not None:
                total += cur_e - cur_s
            cur_s, cur_e = s, e
        else:
            cur_e = max(cur_e, e)
    if cur_e is not None:
        total += cur_e - cur_s
    return total


def speaker_stats(segments: list[Segment], blocks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Per speaker: blocks (utterances), raw segments and talk time (union of intervals)."""
    stats: "OrderedDict[Optional[str], dict[str, Any]]" = OrderedDict()
    for b in blocks:
        st = stats.setdefault(b["speaker"], {
            "name": b["speaker"], "display_name": display_name(b["speaker"]),
            "utterances": 0, "segments": 0, "first_start": b["start"], "_iv": [],
        })
        st["utterances"] += 1
    for seg in segments:
        st = stats[seg.speaker]
        st["segments"] += 1
        st["_iv"].append((seg.start, seg.end))
    out = []
    for n, st in enumerate(stats.values(), start=1):
        talk = _union_seconds(st.pop("_iv"))
        st["talk_seconds"] = round(talk, 3)
        st["id"] = f"S{n}"
        out.append(st)
    out.sort(key=lambda s: -s["talk_seconds"])
    return out


def detect_language(texts: list[str]) -> dict[str, Any]:
    """Cheap stopword vote among pt/en/es. Returns ``code`` None when unsure."""
    words = re.findall(r"[a-zà-öø-ÿ]+", " ".join(texts).lower())
    counts = {lang: sum(1 for w in words if w in sw) for lang, sw in _STOPWORDS.items()}
    total = sum(counts.values())
    if len(words) < 20 or total < 5:
        return {"code": None, "confidence": 0.0, "method": "stopwords", "words": len(words)}
    best = max(counts, key=counts.get)
    return {"code": best, "confidence": round(counts[best] / total, 2),
            "method": "stopwords", "words": len(words)}


def normalize(
    parsed: ParseResult,
    source: dict[str, Any],
    max_gap: float = DEFAULT_MAX_GAP,
) -> dict[str, Any]:
    """Build the normalized transcript document from a parser result.

    ``source`` describes provenance (``kind``, ``path``, ``file_name``, ``sha256``…);
    format and layout are filled from the parser.
    """
    warnings = list(parsed.warnings)
    segments, out_of_order = sort_segments(parsed.segments)
    if out_of_order:
        warnings.append(f"{out_of_order} cue(s) fora de ordem de horário foram reordenados pelo início")
    blocks = group_segments(segments, max_gap=max_gap)
    speakers = speaker_stats(segments, blocks)

    start = min(s.start for s in segments)
    end = max(s.end for s in segments)
    overlaps = sum(
        1 for a, b in zip(segments, segments[1:])
        if b.start < a.end and b.speaker != a.speaker
    )
    unknown = sum(1 for s in segments if s.speaker is None)
    if unknown:
        warnings.append(f"{unknown} trecho(s) sem falante identificado")

    src = dict(source)
    src.setdefault("kind", "file")
    src["format"] = parsed.format
    src["layout"] = parsed.layout
    meeting = dict(parsed.meeting)
    meeting.setdefault("title", None)

    return {
        "schema": SCHEMA,
        "schema_version": SCHEMA_VERSION,
        "source": src,
        "meeting": meeting,
        "imported_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "grouping": {"max_gap_seconds": max_gap, "join_same_utterance": True},
        "language": detect_language([s.text for s in segments]),
        "stats": {
            "segment_count": len(segments),
            "block_count": len(blocks),
            "speaker_count": len([s for s in speakers if s["name"] is not None]),
            "unknown_speaker_segments": unknown,
            "overlapping_segments": overlaps,
            "start": round(start, 3),
            "end": round(end, 3),
            "duration_seconds": round(end - start, 3),
            "times_relative_to": "meeting_start",
            "dropped_notices": parsed.dropped_notices,
        },
        "speakers": speakers,
        "blocks": blocks,
        "segments": [s.to_dict() for s in segments],
        "warnings": warnings,
    }


def segments_from_document(doc: dict[str, Any]) -> list[Segment]:
    """Rebuild segments from a normalized document (for regrouping)."""
    try:
        return [Segment(**s) for s in doc["segments"]]
    except (KeyError, TypeError) as exc:
        raise TranscriptError("transcrição normalizada sem a lista 'segments' válida") from exc


def regroup(doc: dict[str, Any], max_gap: float) -> dict[str, Any]:
    """Return a copy of ``doc`` regrouped with another pause limit."""
    segments = segments_from_document(doc)
    blocks = group_segments(segments, max_gap=max_gap)
    new = dict(doc)
    new["grouping"] = {"max_gap_seconds": max_gap, "join_same_utterance": True}
    new["blocks"] = blocks
    new["speakers"] = speaker_stats(segments, blocks)
    new["stats"] = dict(doc["stats"], block_count=len(blocks))
    return new
