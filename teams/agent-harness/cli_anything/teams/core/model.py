"""Source-independent data model.

Every source (stage 1: downloaded .vtt/.docx file; stage 2: browser session;
stage 3: local audio + speech-to-text) produces a :class:`ParseResult` holding a
flat list of :class:`Segment` objects. The normalizer turns that into the
normalized transcript document (schema :data:`SCHEMA`), so later stages only need
a new parser, never a new exporter.
"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any, Optional

SCHEMA = "cli-anything-teams/transcript"
SCHEMA_VERSION = 2
# Versions this code reads. v1 lacks meeting.date / meeting.catalog / source.mtime;
# they are derived in memory by meeting_meta.upgrade_document.
SUPPORTED_SCHEMA_VERSIONS = (1, 2)

# source.kind values. Only "file" is implemented in stage 1.
SOURCE_KINDS = ("file", "browser-session", "local-audio")


class TranscriptError(ValueError):
    """Input is empty, malformed or not a Teams transcript. Message is user-facing."""


@dataclass
class Segment:
    """One timed piece of speech as found in the source (a VTT cue, a docx entry)."""

    start: float
    end: float
    text: str
    speaker: Optional[str] = None
    cue_id: Optional[str] = None
    # Teams utterance key ("<guid>/<n>"): pieces with the same key are one utterance.
    utterance_key: Optional[str] = None
    end_estimated: bool = False
    line: Optional[int] = None  # 1-based line/paragraph in the source, for errors

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ParseResult:
    """Output of a format parser."""

    segments: list[Segment]
    format: str  # "vtt" | "docx"
    layout: str  # e.g. "teams-vtt", "docx-classic", "docx-modern"
    meeting: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    dropped_notices: int = 0
