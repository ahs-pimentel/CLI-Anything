"""Parser for WebVTT transcripts exported by Microsoft Teams.

Structure produced by Teams today (checked against a real export)::

    WEBVTT

    057d270d-0000-0000-0000-000000000000/47-0
    00:05:12.340 --> 00:05:15.120
    <v Maria Souza - 1234>Bom dia a todos, vamos
    começar a reunião.</v>

- UTF-8, CRLF line endings, ``WEBVTT`` header alone on its line.
- Cue identifier ``<guid>/<n>-<k>``: ``<n>`` is the utterance, ``<k>`` the piece
  Teams split it into. Pieces sharing ``<guid>/<n>`` belong to one utterance.
- Exactly one ``<v Name>…</v>`` per cue; text may span several lines.

The parser is also tolerant of generic WebVTT (no ids, several ``<v>`` spans,
styling tags, entities, missing header) but reports every repair as a warning
instead of guessing silently.
"""

from __future__ import annotations

import html
import re

from cli_anything.teams.core.model import ParseResult, Segment, TranscriptError
from cli_anything.teams.core.timecode import TimecodeError, parse_vtt_timestamp

TEAMS_CUE_ID = re.compile(
    r"^(?P<guid>[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})"
    r"/(?P<n>\d+)-(?P<k>\d+)$"
)
_TIMING = re.compile(r"^\s*(?P<start>\S+)\s+-->\s+(?P<end>\S+)(?P<settings>\s+.*)?$")
_TAG = re.compile(r"(<[^<>]+>)")
_VOICE_OPEN = re.compile(r"^<v(?:\.[^\s>]+)?(?:\s+(?P<name>[^>]*))?>$", re.IGNORECASE)
_VOICE_CLOSE = re.compile(r"^</v\s*>$", re.IGNORECASE)
_SKIP_BLOCKS = ("NOTE", "STYLE", "REGION")


def decode_text(data: bytes) -> tuple[str, list[str]]:
    """Decode transcript bytes. Strips BOM; refuses non-UTF text with a clear error."""
    warnings: list[str] = []
    if data.startswith(b"\xff\xfe") or data.startswith(b"\xfe\xff"):
        text = data.decode("utf-16")
        warnings.append("arquivo em UTF-16; convertido")
    else:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise TranscriptError(
                f"o arquivo não está em UTF-8 (byte inválido na posição {exc.start}); "
                "o Teams exporta VTT em UTF-8 — confira se o arquivo foi alterado"
            ) from exc
    text = text.lstrip("﻿")
    return text, warnings


def _split_blocks(lines: list[str]) -> list[tuple[int, list[str]]]:
    """Split into blank-line separated blocks, keeping the 1-based first line number."""
    blocks: list[tuple[int, list[str]]] = []
    current: list[str] = []
    start = 0
    for idx, line in enumerate(lines, start=1):
        if line.strip() == "":
            if current:
                blocks.append((start, current))
                current = []
            continue
        if not current:
            start = idx
        current.append(line)
    if current:
        blocks.append((start, current))
    return blocks


def _clean_text(raw: str) -> str:
    text = html.unescape(raw)
    return re.sub(r"\s+", " ", text).strip()


def parse_payload(payload: str) -> list[tuple[str | None, str]]:
    """Split a cue payload into ``(speaker, text)`` spans using ``<v>`` tags.

    Styling tags (``<c>``, ``<i>``, inline timestamps…) are removed, entities
    unescaped and line breaks turned into spaces. Text outside any ``<v>`` gets
    speaker ``None``.
    """
    spans: list[list] = []  # [speaker, [parts]]
    speaker: str | None = None
    for token in _TAG.split(payload):
        if not token:
            continue
        if token.startswith("<") and token.endswith(">"):
            m = _VOICE_OPEN.match(token)
            if m:
                name = _clean_text(m.group("name") or "")
                speaker = name or None
                spans.append([speaker, []])
            elif _VOICE_CLOSE.match(token):
                speaker = None
                spans.append([None, []])
            continue  # any other tag: drop markup, keep text
        if not spans:
            spans.append([speaker, []])
        spans[-1][1].append(token)

    merged: list[tuple[str | None, str]] = []
    for spk, parts in spans:
        text = _clean_text("".join(parts))
        if not text:
            continue
        if merged and merged[-1][0] == spk:
            merged[-1] = (spk, f"{merged[-1][1]} {text}")
        else:
            merged.append((spk, text))
    return merged


def parse_vtt_text(text: str) -> ParseResult:
    """Parse WebVTT text (already decoded) into segments."""
    warnings: list[str] = []
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if not text.strip():
        raise TranscriptError("arquivo vazio: não há nenhum conteúdo para importar")

    lines = text.split("\n")
    blocks = _split_blocks(lines)

    first_line = blocks[0][1][0].strip()
    if re.match(r"^WEBVTT(?:[ \t].*)?$", first_line):
        blocks = blocks[1:]
    elif any("-->" in ln for ln in lines):
        warnings.append("cabeçalho WEBVTT ausente; o arquivo foi lido como WebVTT mesmo assim")
    else:
        raise TranscriptError(
            "o arquivo não parece ser WebVTT: não tem cabeçalho 'WEBVTT' nem linhas de horário '-->'"
        )

    cues: list[dict] = []
    empty_cues = 0
    teams_ids = 0
    cue_count = 0
    for start_line, block in blocks:
        head = block[0].strip()
        if any(head == kw or head.startswith(kw + " ") or head.startswith(kw + "\t")
               for kw in _SKIP_BLOCKS):
            continue
        timing_idx = next((i for i, ln in enumerate(block) if "-->" in ln), None)
        if timing_idx is None:
            if cues:
                cues[-1]["payload"] += "\n" + "\n".join(block)
                warnings.append(
                    f"linha {start_line}: texto sem horário após linha em branco; "
                    f"anexado ao cue anterior (linha {cues[-1]['line']})"
                )
            else:
                warnings.append(f"linha {start_line}: bloco sem horário antes do primeiro cue; ignorado")
            continue
        if timing_idx > 1:
            raise TranscriptError(
                f"linha {start_line}: cue com {timing_idx} linhas antes do horário; "
                "esperado no máximo um identificador"
            )
        cue_id = block[0].strip() if timing_idx == 1 else None
        timing_line_no = start_line + timing_idx
        m = _TIMING.match(block[timing_idx])
        if not m:
            raise TranscriptError(f"linha {timing_line_no}: linha de horário inválida: {block[timing_idx].strip()!r}")
        try:
            start = parse_vtt_timestamp(m.group("start"))
            end = parse_vtt_timestamp(m.group("end"))
        except TimecodeError as exc:
            raise TranscriptError(f"linha {timing_line_no}: {exc}") from exc
        if end < start:
            raise TranscriptError(
                f"linha {timing_line_no}: o fim do cue ({m.group('end')}) vem antes do início ({m.group('start')})"
            )
        cue_count += 1
        utterance_key = None
        if cue_id:
            idm = TEAMS_CUE_ID.match(cue_id)
            if idm:
                teams_ids += 1
                utterance_key = f"{idm.group('guid').lower()}/{idm.group('n')}"
        cues.append({"start": start, "end": end, "cue_id": cue_id, "key": utterance_key,
                     "line": timing_line_no, "payload": "\n".join(block[timing_idx + 1:])})

    segments: list[Segment] = []
    for cue in cues:
        spans = parse_payload(cue["payload"])
        if not spans:
            empty_cues += 1
            continue
        for speaker, span_text in spans:
            segments.append(Segment(
                start=cue["start"], end=cue["end"], text=span_text, speaker=speaker,
                cue_id=cue["cue_id"], utterance_key=cue["key"], line=cue["line"],
            ))

    if empty_cues:
        warnings.append(f"{empty_cues} cue(s) sem texto foram ignorados")
    if not segments:
        raise TranscriptError("nenhuma fala encontrada: o arquivo não tem cues com texto")

    layout = "teams-vtt" if cue_count and teams_ids == cue_count else "webvtt"
    if layout == "webvtt" and teams_ids:
        warnings.append(f"só {teams_ids} de {cue_count} cues têm identificador no formato do Teams")
    return ParseResult(segments=segments, format="vtt", layout=layout, warnings=warnings)


def parse_vtt_file(path: str) -> ParseResult:
    """Read and parse a ``.vtt`` file."""
    with open(path, "rb") as f:
        data = f.read()
    if not data.strip(b" \t\r\n\xef\xbb\xbf"):
        raise TranscriptError(f"arquivo vazio: {path}")
    text, warnings = decode_text(data)
    result = parse_vtt_text(text)
    result.warnings[:0] = warnings
    return result
