"""Parser for ``.docx`` transcripts downloaded from Microsoft Teams.

Microsoft does not document the internal layout of this file. Two layouts are
supported, both taken from public sources (see ``TEAMS.md``):

**Classic** (sample ``transcript-01.docx`` of the open-source project
``endjin/TeamsTranscript``): one Word paragraph per entry, lines separated by
``<w:br/>``::

    0:0:0.0 --> 0:0:1.250
    Jane Doe
    Hi! I'm Jane Doe, CEO.

**Modern** (Teams/Stream download, described by several open-source parsers):
title, date and duration at the top, then a header line per turn with the name
and the time separated by a tab or a wide gap, then the text paragraph(s)::

    Weekly sync
    October 3, 2023, 2:00PM
    45m 12s

    Jane Doe   0:03
    Hello everyone.

The modern layout has no end time; ends are estimated from the next turn and
flagged ``end_estimated``. "X started transcription" style notices are removed
and counted. No third-party dependency: the file is read with ``zipfile`` and
``xml.etree``.
"""

from __future__ import annotations

import re
import zipfile
import xml.etree.ElementTree as ET

from cli_anything.teams.core.model import ParseResult, Segment, TranscriptError
from cli_anything.teams.core.timecode import TimecodeError, parse_clock

W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

_CLASSIC_TIMING = re.compile(
    r"^\s*(?P<start>\d+:\d+:\d+(?:[.,]\d+)?)\s*-->\s*(?P<end>\d+:\d+:\d+(?:[.,]\d+)?)\s*$"
)
_MODERN_HEADER = re.compile(
    r"^(?P<name>\S.*?)(?:\t+|\s{2,})(?P<ts>\d{1,3}:\d{2}(?::\d{2})?)\s*$"
)
_DURATION = re.compile(r"^(?:(\d+)\s*h\s*)?(?:(\d+)\s*m(?:in)?\s*)?(?:(\d+)\s*s)?$", re.IGNORECASE)
_NOTICE = re.compile(
    r"(?:\b(?:started|stopped) transcription\s*$)"
    r"|(?:\b(?:iniciou|interrompeu|parou|encerrou) a transcrição\s*$)"
    r"|(?:^AI-generated content may be incorrect\.?$)"
    r"|(?:^O conteúdo gerado por IA pode estar incorreto\.?$)",
    re.IGNORECASE,
)


def extract_paragraphs(path: str) -> list[str]:
    """Return the text of each body paragraph; ``<w:br/>`` -> ``\\n``, ``<w:tab/>`` -> ``\\t``."""
    try:
        with zipfile.ZipFile(path) as zf:
            try:
                xml_bytes = zf.read("word/document.xml")
            except KeyError as exc:
                raise TranscriptError(
                    f"{path}: não é um documento Word válido (falta word/document.xml)"
                ) from exc
    except zipfile.BadZipFile as exc:
        raise TranscriptError(f"{path}: o arquivo .docx está corrompido ou não é um .docx") from exc
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as exc:
        raise TranscriptError(f"{path}: XML do documento inválido ({exc})") from exc

    paragraphs: list[str] = []
    for p in root.iter(f"{W_NS}p"):
        parts: list[str] = []
        for el in p.iter():
            tag = el.tag
            if tag == f"{W_NS}t":
                parts.append(el.text or "")
            elif tag == f"{W_NS}tab":
                parts.append("\t")
            elif tag in (f"{W_NS}br", f"{W_NS}cr"):
                parts.append("\n")
        paragraphs.append("".join(parts))
    return paragraphs


def _lines(paragraphs: list[str]) -> list[tuple[int, str]]:
    """Flatten paragraphs into (paragraph_number, line) pairs, dropping blank lines."""
    out: list[tuple[int, str]] = []
    for idx, para in enumerate(paragraphs, start=1):
        for line in para.split("\n"):
            if line.strip():
                out.append((idx, line.rstrip()))
    return out


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _parse_classic(lines: list[tuple[int, str]]) -> ParseResult:
    warnings: list[str] = []
    segments: list[Segment] = []
    dropped = 0
    i = 0
    n = len(lines)
    preamble = []
    while i < n and not _CLASSIC_TIMING.match(lines[i][1]):
        preamble.append(lines[i][1])
        i += 1
    if preamble:
        warnings.append(f"{len(preamble)} linha(s) antes da primeira fala ignoradas")
    while i < n:
        para_no, timing = lines[i]
        m = _CLASSIC_TIMING.match(timing)
        i += 1
        body: list[str] = []
        while i < n and not _CLASSIC_TIMING.match(lines[i][1]):
            body.append(lines[i][1])
            i += 1
        try:
            start = parse_clock(m.group("start"))
            end = parse_clock(m.group("end"))
        except TimecodeError as exc:
            raise TranscriptError(f"parágrafo {para_no}: {exc}") from exc
        if end < start:
            raise TranscriptError(f"parágrafo {para_no}: o fim ({m.group('end')}) vem antes do início ({m.group('start')})")
        if not body:
            warnings.append(f"parágrafo {para_no}: entrada sem falante nem texto; ignorada")
            continue
        if len(body) == 1:
            if _NOTICE.search(body[0]):
                dropped += 1
                continue
            warnings.append(f"parágrafo {para_no}: entrada com uma só linha; lida como texto sem falante")
            speaker, text = None, _clean(body[0])
        else:
            speaker, text = _clean(body[0]) or None, _clean(" ".join(body[1:]))
        if _NOTICE.search(text):
            dropped += 1
            continue
        segments.append(Segment(start=start, end=end, text=text, speaker=speaker, line=para_no))
    return ParseResult(segments=segments, format="docx", layout="docx-classic",
                       warnings=warnings, dropped_notices=dropped)


def _parse_duration(text: str) -> float | None:
    m = _DURATION.match(text.strip())
    if not m or not any(m.groups()):
        return None
    h, mi, s = (int(g) if g else 0 for g in m.groups())
    return h * 3600 + mi * 60 + s


def _parse_modern(lines: list[tuple[int, str]]) -> ParseResult:
    warnings: list[str] = []
    meeting: dict = {}
    dropped = 0
    # A header's time never goes backwards; a "header-looking" line whose time is
    # earlier than the previous header is treated as speech text.
    headers: list[int] = []
    last_ts = -1.0
    for idx, (_, ln) in enumerate(lines):
        hm = _MODERN_HEADER.match(ln)
        if not hm:
            continue
        try:
            ts = parse_clock(hm.group("ts"))
        except TimecodeError:
            continue
        if ts < last_ts:
            warnings.append(f"linha {ln!r} parece cabeçalho mas o horário volta no tempo; lida como texto")
            continue
        headers.append(idx)
        last_ts = ts
    first = headers[0]

    preamble = [ln for _, ln in lines[:first]]
    rest_pre: list[str] = []
    for ln in preamble:
        if _NOTICE.search(ln):
            dropped += 1
            continue
        dur = _parse_duration(ln)
        if dur is not None and "duration_seconds" not in meeting:
            meeting["duration_seconds"] = dur
            continue
        rest_pre.append(_clean(ln))
    if rest_pre:
        meeting["title"] = rest_pre[0]
        if len(rest_pre) > 1:
            meeting["date_text"] = rest_pre[1]
        if len(rest_pre) > 2:
            warnings.append(f"{len(rest_pre) - 2} linha(s) do cabeçalho do documento não reconhecidas")

    raw: list[tuple[int, str, float, list[str]]] = []
    for pos, hidx in enumerate(headers):
        para_no, header = lines[hidx]
        hm = _MODERN_HEADER.match(header)
        try:
            start = parse_clock(hm.group("ts"))
        except TimecodeError as exc:
            raise TranscriptError(f"parágrafo {para_no}: {exc}") from exc
        stop = headers[pos + 1] if pos + 1 < len(headers) else len(lines)
        body = []
        for _, ln in lines[hidx + 1:stop]:
            if _NOTICE.search(ln):
                dropped += 1
            else:
                body.append(ln)
        raw.append((para_no, _clean(hm.group("name")), start, body))

    segments: list[Segment] = []
    for pos, (para_no, name, start, body) in enumerate(raw):
        text = _clean(" ".join(body))
        if not text:
            warnings.append(f"parágrafo {para_no}: fala de {name!r} sem texto; ignorada")
            continue
        if pos + 1 < len(raw):
            end = max(start, raw[pos + 1][2])
        elif meeting.get("duration_seconds") is not None and meeting["duration_seconds"] >= start:
            end = float(meeting["duration_seconds"])
        else:
            end = start
        segments.append(Segment(start=start, end=end, text=text, speaker=name or None,
                                end_estimated=True, line=para_no))
    warnings.append("o .docx não traz horário de fim; o fim de cada fala foi estimado pelo início da seguinte")
    return ParseResult(segments=segments, format="docx", layout="docx-modern",
                       meeting=meeting, warnings=warnings, dropped_notices=dropped)


def parse_docx_paragraphs(paragraphs: list[str]) -> ParseResult:
    """Detect the layout and parse already-extracted paragraphs."""
    lines = _lines(paragraphs)
    if not lines:
        raise TranscriptError("documento vazio: o .docx não tem texto")
    if any(_CLASSIC_TIMING.match(ln) for _, ln in lines):
        result = _parse_classic(lines)
    elif any(_MODERN_HEADER.match(ln) for _, ln in lines):
        result = _parse_modern(lines)
    else:
        raise TranscriptError(
            "o .docx não tem o formato de transcrição do Teams: não foram encontradas linhas "
            "'0:0:0.0 --> 0:0:1.250' nem cabeçalhos 'Nome   0:03'"
        )
    if not result.segments:
        raise TranscriptError("nenhuma fala encontrada no .docx")
    if result.dropped_notices:
        result.warnings.append(f"{result.dropped_notices} aviso(s) de início/fim de transcrição removidos")
    return result


def parse_docx_file(path: str) -> ParseResult:
    """Read and parse a Teams ``.docx`` transcript."""
    return parse_docx_paragraphs(extract_paragraphs(path))
