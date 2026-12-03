"""Exporters: normalized transcript -> text ready for an agent to draft meeting minutes."""

from __future__ import annotations

import json
from typing import Any, Callable, Optional

from cli_anything.teams.core.normalizer import UNKNOWN_SPEAKER_LABEL
from cli_anything.teams.core.timecode import format_duration, format_hms

LANG_NAMES = {"pt": "português", "en": "inglês", "es": "espanhol"}
FORMAT_LABELS = {
    "vtt": "arquivo VTT exportado do Microsoft Teams",
    "docx": "arquivo DOCX exportado do Microsoft Teams",
    "teams-web": "painel de transcrição do Teams web (lido da tela)",
}


def _name(entry: dict[str, Any], full_names: bool) -> str:
    name = entry.get("speaker", entry.get("name"))
    if name is None:
        return UNKNOWN_SPEAKER_LABEL
    return name if full_names else (entry.get("display_name") or name)


def _participants(doc: dict[str, Any], full_names: bool) -> list[dict[str, Any]]:
    return [
        {
            "name": _name(s, full_names),
            "utterances": s["utterances"],
            "talk_seconds": s["talk_seconds"],
            "identified": s["name"] is not None,
        }
        for s in doc["speakers"]
    ]


def _language_label(doc: dict[str, Any]) -> str:
    lang = doc.get("language") or {}
    code = lang.get("code")
    if not code:
        return "não detectado"
    return f"{LANG_NAMES.get(code, code)} ({code}, estimativa por palavras frequentes)"


def _source_label(doc: dict[str, Any]) -> str:
    src = doc["source"]
    label = FORMAT_LABELS.get(src.get("format"), src.get("format", "desconhecida"))
    if src.get("file_name"):
        label += f" (`{src['file_name']}`)"
    return label


def _speech_line(block: dict[str, Any], timestamps: bool, full_names: bool) -> str:
    prefix = f"[{format_hms(block['start'])}] " if timestamps else ""
    return f"{prefix}{_name(block, full_names)}: {block['text']}"


def render_markdown(doc: dict[str, Any], timestamps: bool = True, full_names: bool = False) -> str:
    stats = doc["stats"]
    meeting = doc.get("meeting", {})
    title = meeting.get("title") or "Reunião do Microsoft Teams"
    lines = [f"# Transcrição: {title}", "", "## Metadados", ""]
    lines.append(f"- Origem: {_source_label(doc)}")
    if meeting.get("date_text"):
        lines.append(f"- Data informada no arquivo: {meeting['date_text']}")
    lines.append(f"- Idioma: {_language_label(doc)}")
    lines.append(
        f"- Trecho transcrito (horário relativo ao início da reunião): "
        f"{format_hms(stats['start'])} a {format_hms(stats['end'])}"
    )
    lines.append(f"- Duração transcrita: {format_duration(stats['duration_seconds'])}")
    if meeting.get("duration_seconds") is not None:
        lines.append(f"- Duração da reunião informada no arquivo: {format_duration(meeting['duration_seconds'])}")
    lines.append(
        f"- Falas: {len(doc['blocks'])} (agrupadas a partir de {stats['segment_count']} trechos "
        f"do Teams; pausa máxima dentro de uma fala: {doc['grouping']['max_gap_seconds']:g} s)"
    )
    parts = _participants(doc, full_names)
    identified = [p for p in parts if p["identified"]]
    lines.append(f"- Participantes que falaram ({len(identified)}):")
    for p in parts:
        lines.append(
            f"  - {p['name']}: {p['utterances']} fala(s), {format_duration(p['talk_seconds'])} de fala"
        )
    lines.append("")
    notes = ["Transcrição automática do Teams: pode conter erros de reconhecimento; não foi corrigida."]
    if any(b.get("end_estimated") for b in doc["blocks"]):
        notes.append("O arquivo de origem não traz horário de fim; durações são estimativas.")
    if stats.get("overlapping_segments"):
        notes.append(f"Há {stats['overlapping_segments']} trecho(s) com fala sobreposta de pessoas diferentes.")
    for note in notes:
        lines.append(f"> {note}")
    lines += ["", "## Falas", ""]
    for b in doc["blocks"]:
        lines.append(_speech_line(b, timestamps, full_names))
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def render_text(doc: dict[str, Any], timestamps: bool = True, full_names: bool = False) -> str:
    stats = doc["stats"]
    meeting = doc.get("meeting", {})
    names = [p["name"] for p in _participants(doc, full_names) if p["identified"]]
    head = [
        f"Reunião: {meeting.get('title') or 'Reunião do Microsoft Teams'}",
        f"Trecho transcrito: {format_hms(stats['start'])} a {format_hms(stats['end'])} "
        f"({format_duration(stats['duration_seconds'])})",
        f"Participantes que falaram: {', '.join(names) if names else 'nenhum identificado'}",
        "",
    ]
    body = [_speech_line(b, timestamps, full_names) for b in doc["blocks"]]
    return "\n".join(head + body) + "\n"


def render_json(doc: dict[str, Any], timestamps: bool = True, full_names: bool = False) -> str:
    stats = doc["stats"]
    utterances = []
    for b in doc["blocks"]:
        item: dict[str, Any] = {"speaker": _name(b, full_names), "text": b["text"]}
        if timestamps:
            item = {"start": format_hms(b["start"]), "end": format_hms(b["end"]), **item}
        utterances.append(item)
    out = {
        "title": doc.get("meeting", {}).get("title"),
        "meeting": doc.get("meeting", {}),
        "source": {k: doc["source"].get(k) for k in ("kind", "format", "layout", "file_name")},
        "language": (doc.get("language") or {}).get("code"),
        "start": format_hms(stats["start"]),
        "end": format_hms(stats["end"]),
        "duration_seconds": stats["duration_seconds"],
        "times_relative_to": stats.get("times_relative_to"),
        "participants": _participants(doc, full_names),
        "utterances": utterances,
        "notes": doc.get("warnings", []),
    }
    return json.dumps(out, ensure_ascii=False, indent=2) + "\n"


EXPORT_FORMATS: dict[str, Callable[..., str]] = {
    "md": render_markdown,
    "txt": render_text,
    "json": render_json,
}


def render(doc: dict[str, Any], fmt: str, timestamps: bool = True, full_names: bool = False) -> str:
    """Render ``doc`` in ``fmt`` (``md``, ``txt`` or ``json``)."""
    try:
        fn = EXPORT_FORMATS[fmt]
    except KeyError:
        raise ValueError(f"formato desconhecido: {fmt!r}; use um de {', '.join(EXPORT_FORMATS)}") from None
    return fn(doc, timestamps=timestamps, full_names=full_names)


def write_output(text: str, path: Optional[str]) -> Optional[str]:
    """Write rendered text to ``path`` (UTF-8, LF). Returns the path or None."""
    if not path:
        return None
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    return path
