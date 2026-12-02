"""Timestamp parsing and formatting shared by every parser and exporter.

All times inside the normalized model are float seconds relative to the start of
the meeting (Teams writes cue times relative to the meeting, not to the moment
transcription started).
"""

from __future__ import annotations

import re

# WebVTT: [HH:]MM:SS.mmm  (Teams always writes HH:MM:SS.mmm; "," tolerated).
_VTT_TS = re.compile(r"^(?:(\d+):)?(\d{2}):(\d{2})(?:[.,](\d{1,3}))?$")

# Clock used by the .docx layouts: "0:0:2.90", "1:02:03", "0:03", "62:10".
_CLOCK = re.compile(r"^(\d+):(\d{1,2})(?::(\d{1,2}))?(?:[.,](\d+))?$")


class TimecodeError(ValueError):
    """Raised when a timestamp cannot be parsed."""


def _fraction(digits: str | None) -> float:
    """Read a fractional-second digit string as a decimal fraction ("90" -> 0.90)."""
    if not digits:
        return 0.0
    return int(digits) / (10 ** len(digits))


def parse_vtt_timestamp(value: str) -> float:
    """Parse a WebVTT timestamp (``HH:MM:SS.mmm`` or ``MM:SS.mmm``) to seconds."""
    m = _VTT_TS.match(value.strip())
    if not m:
        raise TimecodeError(f"horário WebVTT inválido: {value!r}")
    hours = int(m.group(1) or 0)
    minutes = int(m.group(2))
    seconds = int(m.group(3))
    if minutes > 59 or seconds > 59:
        raise TimecodeError(f"horário WebVTT inválido: {value!r}")
    return hours * 3600 + minutes * 60 + seconds + _fraction(m.group(4))


def parse_clock(value: str) -> float:
    """Parse a loose clock string used in .docx transcripts to seconds.

    ``H:M:S[.f]`` (three fields) or ``M:SS`` (two fields). The fractional part is
    read as a decimal fraction, so ``0:0:2.90`` is 2.9 s.
    """
    m = _CLOCK.match(value.strip())
    if not m:
        raise TimecodeError(f"horário inválido: {value!r}")
    a, b, c, frac = m.groups()
    if c is None:  # M:SS
        minutes, seconds = int(a), int(b)
        if seconds > 59:
            raise TimecodeError(f"horário inválido: {value!r}")
        return minutes * 60 + seconds + _fraction(frac)
    hours, minutes, seconds = int(a), int(b), int(c)
    if minutes > 59 or seconds > 59:
        raise TimecodeError(f"horário inválido: {value!r}")
    return hours * 3600 + minutes * 60 + seconds + _fraction(frac)


def format_hms(seconds: float | None) -> str:
    """Format seconds as ``HH:MM:SS`` (truncated to the second)."""
    if seconds is None:
        return "--:--:--"
    total = int(max(0.0, seconds))
    return f"{total // 3600:02d}:{(total % 3600) // 60:02d}:{total % 60:02d}"


def format_vtt(seconds: float) -> str:
    """Format seconds as ``HH:MM:SS.mmm``."""
    ms = int(round(max(0.0, seconds) * 1000))
    return f"{ms // 3600000:02d}:{(ms % 3600000) // 60000:02d}:{(ms % 60000) // 1000:02d}.{ms % 1000:03d}"


def format_duration(seconds: float | None) -> str:
    """Human duration in Portuguese-friendly compact form: ``1h 02min 03s``."""
    if seconds is None:
        return "desconhecida"
    total = int(round(max(0.0, seconds)))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h}h {m:02d}min {s:02d}s"
    if m:
        return f"{m}min {s:02d}s"
    return f"{s}s"
