#!/usr/bin/env python3
"""Microsoft Teams transcript CLI: import and normalize meeting transcripts.

Stage 1 reads the transcript file downloaded from Teams (``.vtt`` or ``.docx``)
and turns it into a normalized JSON transcript ready for an agent to draft
meeting minutes. No network, authentication or browser access.

Usage:
    cli-anything-teams transcript import reuniao.vtt
    cli-anything-teams transcript import ~/Downloads/transcricoes/
    cli-anything-teams transcript list --client acme
    cli-anything-teams transcript search "homologação" --context 1
    cli-anything-teams transcript info
    cli-anything-teams transcript speakers
    cli-anything-teams transcript export --format md -o ata-insumo.md
    cli-anything-teams --json transcript info reuniao.vtt
    sea-teams transcript list            # same program under its alias
    cli-anything-teams            # interactive REPL
"""

from __future__ import annotations

import functools
import json
import os
import re
import shlex
import sys
from typing import Any, Optional

import click

from cli_anything.teams import __version__
from cli_anything.teams.core import export as export_mod
from cli_anything.teams.core import library, meeting_meta, textsearch
from cli_anything.teams.core import session as session_mod
from cli_anything.teams.core import transcript as tr_mod
from cli_anything.teams.core.model import TranscriptError
from cli_anything.teams.core.progname import prog_name
from cli_anything.teams.core.normalizer import DEFAULT_MAX_GAP, UNKNOWN_SPEAKER_LABEL
from cli_anything.teams.core.timecode import format_duration, format_hms

_json_output = False
_repl_mode = False
_transcript_opt: Optional[str] = None


def output(data: Any, message: str = "") -> None:
    """Print JSON (``--json``) or a readable rendering."""
    if _json_output:
        click.echo(json.dumps(data, indent=2, ensure_ascii=False, default=str))
        return
    if message:
        click.echo(message)
    if isinstance(data, dict):
        _print_dict(data)
    elif isinstance(data, list):
        for item in data:
            click.echo(f"- {item}")
    elif data is not None:
        click.echo(str(data))


def _print_dict(d: dict, indent: int = 0) -> None:
    prefix = "  " * indent
    for k, v in d.items():
        if isinstance(v, dict):
            click.echo(f"{prefix}{k}:")
            _print_dict(v, indent + 1)
        elif isinstance(v, list):
            click.echo(f"{prefix}{k}:")
            for item in v:
                click.echo(f"{prefix}  - {item}")
        else:
            click.echo(f"{prefix}{k}: {v}")


def handle_error(func):
    """Consistent error reporting: JSON error object or ``Error:`` on stderr; exit 1."""
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except (TranscriptError, ValueError, OSError) as e:
            if _json_output:
                err = {"error": str(e), "type": type(e).__name__}
                if getattr(e, "details", None):
                    err["details"] = e.details
                click.echo(json.dumps(err, ensure_ascii=False))
            else:
                click.echo(f"Error: {e}", err=True)
            if not _repl_mode:
                sys.exit(getattr(e, "exit_code", 1))
    return wrapper


def _resolve_source(source: Optional[str]) -> str:
    """Argument -> global --transcript -> current transcript from the session.

    A value that is not an existing path may be a library id (see ``transcript list``).
    """
    path = source or _transcript_opt or session_mod.get_current()
    if not path:
        raise TranscriptError(
            "nenhuma transcrição informada: passe um arquivo (.vtt, .docx ou .json normalizado), "
            "use --transcript, ou rode 'transcript import <arquivo>' antes"
        )
    if not os.path.exists(path):
        by_id = library.resolve_id(path)
        if by_id:
            return by_id
    return path


# ── Main group ───────────────────────────────────────────────────
@click.group(invoke_without_command=True)
@click.option("--json", "use_json", is_flag=True, help="Saída em JSON (para agentes).")
@click.option("--transcript", "transcript_path", type=click.Path(dir_okay=False), default=None,
              help="Transcrição a usar (.json normalizado, .vtt ou .docx) no lugar da atual.")
@click.version_option(__version__)  # shows the invoked name: cli-anything-teams or sea-teams
@click.pass_context
def cli(ctx, use_json, transcript_path):
    """Microsoft Teams transcript CLI: importa e normaliza transcrições de reunião.

    Sem subcomando, abre o REPL interativo.
    """
    global _json_output, _transcript_opt
    _json_output = use_json
    _transcript_opt = transcript_path
    try:
        session_mod.secure_state_dir()  # tighten an existing state folder (700/600)
    except OSError:
        pass
    if ctx.invoked_subcommand is None:
        ctx.invoke(repl)


@cli.group()
def transcript():
    """Importar, inspecionar e exportar transcrições."""


_max_gap_option = click.option(
    "--max-gap", type=float, default=None,
    help=f"Pausa máxima, em segundos, entre trechos da mesma pessoa para juntá-los num bloco "
         f"(padrão {DEFAULT_MAX_GAP:g}). Pedaços da mesma fala do Teams são sempre juntados.",
)


def _parse_date_opt(value: Optional[str]):
    return meeting_meta.parse_date_arg(value) if value else None


@transcript.command("import")
@click.argument("files", nargs=-1, required=True, type=click.Path())
@click.option("-o", "--output", "out", default=None,
              help="Onde gravar o JSON normalizado (só com um arquivo). '-' imprime o JSON "
                   "completo e não grava. Padrão: $CLI_ANYTHING_TEAMS_HOME/transcripts/<nome>.json")
@_max_gap_option
@click.option("--date", "date_text", default=None, metavar="AAAA-MM-DD",
              help="Data da reunião. Sem ela, usa a data do cabeçalho do .docx ou estima pela "
                   "data de modificação do arquivo (marcada como estimada).")
@click.option("-r", "--recursive", is_flag=True, help="Em pastas, incluir subpastas.")
@click.option("--force", is_flag=True, help="Regravar mesmo quando nada mudou.")
@click.option("--no-current", is_flag=True, help="Não marcar como transcrição atual.")
@handle_error
def transcript_import(files, out, max_gap, date_text, recursive, force, no_current):
    """Importa .vtt/.docx do Teams: um arquivo, vários, ou pastas inteiras.

    Reimportar o mesmo arquivo não duplica: a saída diz se foi importado,
    atualizado ou mantido. Só a importação de um único arquivo muda a
    transcrição atual.
    """
    meeting_date = _parse_date_opt(date_text)
    single = len(files) == 1 and not os.path.isdir(files[0])
    if not single and out:
        raise TranscriptError("-o/--output só vale para um único arquivo")
    if single and out == "-":
        doc = tr_mod.import_file(files[0], max_gap=DEFAULT_MAX_GAP if max_gap is None else max_gap,
                                 meeting_date=meeting_date)
        click.echo(json.dumps(doc, indent=2, ensure_ascii=False))
        return
    if single:
        res = library.import_into_library(files[0], max_gap=max_gap, meeting_date=meeting_date,
                                          force=force, output=out)
        if not no_current:
            session_mod.set_current(res["path"])
        summary = {"output": res["path"], "current": not no_current, "status": res["status"],
                   "status_label": library.STATUS_LABELS[res["status"]], "reason": res["reason"],
                   "id": library.entry_id(res["path"]), **tr_mod.info(res["doc"])}
        if _json_output:
            output(summary)
            return
        verb = {"imported": "Transcrição importada", "updated": "Transcrição atualizada",
                "kept": "Transcrição mantida (sem mudança)"}[res["status"]]
        click.echo(f"{verb}: {res['path']}")
        if res["reason"]:
            click.echo(f"Motivo: {res['reason']}")
        click.echo(f"Data: {_date_text(summary['date'])}")
        return

    paths, errors = library.collect_sources(files, recursive=recursive)
    results = [{"file": e["file"], "status": "failed", "error": e["error"]} for e in errors]
    for path in paths:
        try:
            res = library.import_into_library(path, max_gap=max_gap, meeting_date=meeting_date,
                                              force=force)
        except (TranscriptError, OSError) as exc:
            results.append({"file": path, "status": "failed", "error": str(exc)})
            continue
        doc = res["doc"]
        results.append({
            "file": path, "status": res["status"], "reason": res["reason"],
            "output": res["path"], "id": library.entry_id(res["path"]),
            "title": doc.get("meeting", {}).get("title"),
            "date": doc.get("meeting", {}).get("date"),
            "utterance_count": len(doc["blocks"]),
            "warnings": len(doc.get("warnings", [])),
            "layout": doc["source"].get("layout"),
        })
    counts = {k: sum(1 for r in results if r["status"] == k) for k in library.STATUS_LABELS}
    failed = counts["failed"]
    if _json_output:
        click.echo(json.dumps({"results": results, "summary": counts, "current_changed": False},
                              indent=2, ensure_ascii=False, default=str))
    else:
        rows = []
        for r in results:
            note = r.get("reason") or r.get("error") or ""
            if r.get("warnings"):
                note = "; ".join(x for x in (note, f"{r['warnings']} aviso(s): confira com 'transcript info'") if x)
            rows.append([library.STATUS_LABELS[r["status"]], os.path.basename(r["file"]) or r["file"],
                         r.get("id") or "", note])
        _print_table(["Status", "Arquivo", "ID", "Observação"], rows, max_widths=[10, 60, 50, 70])
        click.echo(f"\n{counts['imported']} importado(s), {counts['updated']} atualizado(s), "
                   f"{counts['kept']} mantido(s), {failed} com erro. "
                   f"A transcrição atual não foi alterada.")
    if failed and not _repl_mode:
        sys.exit(1)


@transcript.command("export")
@click.argument("source", required=False)
@click.option("--format", "-f", "fmt", type=click.Choice(sorted(export_mod.EXPORT_FORMATS)),
              default="md", show_default=True, help="Formato de saída.")
@click.option("-o", "--output", "out", default=None, help="Arquivo de saída (padrão: stdout).")
@click.option("--no-timestamps", is_flag=True, help="Omitir os horários das falas.")
@click.option("--full-names", is_flag=True,
              help="Usar o nome completo do Teams (com sufixos como ' - 1234').")
@_max_gap_option
@handle_error
def transcript_export(source, fmt, out, no_timestamps, full_names, max_gap):
    """Converte a transcrição em texto pronto para um agente redigir a ata."""
    doc = tr_mod.load_any(_resolve_source(source), max_gap=max_gap)
    text = export_mod.render(doc, fmt, timestamps=not no_timestamps, full_names=full_names)
    if out:
        export_mod.write_output(text, out)
        output({"output": out, "format": fmt, "bytes": len(text.encode("utf-8")),
                "blocks": len(doc["blocks"])}, f"Exportado para {out}")
    elif _json_output:
        click.echo(json.dumps({"format": fmt, "blocks": len(doc["blocks"]), "content": text},
                              indent=2, ensure_ascii=False))
    else:
        click.echo(text, nl=False)


@transcript.command("speakers")
@click.argument("source", required=False)
@_max_gap_option
@handle_error
def transcript_speakers(source, max_gap):
    """Lista quem falou, com número de falas e tempo total de fala."""
    doc = tr_mod.load_any(_resolve_source(source), max_gap=max_gap)
    data = tr_mod.speakers(doc)
    if _json_output:
        output(data)
        return
    width = max(len(s["display_name"] or UNKNOWN_SPEAKER_LABEL) for s in data)
    click.echo(f"{'Falante':<{width}}  Falas  Trechos  Tempo de fala")
    for s in data:
        name = s["display_name"] or UNKNOWN_SPEAKER_LABEL
        click.echo(f"{name:<{width}}  {s['utterances']:>5}  {s['segments']:>7}  "
                   f"{format_hms(round(s['talk_seconds']))}")


@transcript.command("info")
@click.argument("source", required=False)
@_max_gap_option
@handle_error
def transcript_info(source, max_gap):
    """Resumo: duração, falas, falantes, origem e idioma."""
    doc = tr_mod.load_any(_resolve_source(source), max_gap=max_gap)
    data = tr_mod.info(doc)
    if _json_output:
        output(data)
        return
    lang = data["language"] or {}
    click.echo(f"Título:        {data['title']}")
    cat = data.get("catalog") or {}
    if cat.get("client"):
        click.echo(f"Cliente:       {cat['client']} | Projeto: {cat['project']} | Assunto: {cat['subject']}")
    click.echo(f"Data:          {_date_text(data.get('date'))}")
    click.echo(f"Origem:        {data['source'].get('format')} ({data['source'].get('layout')}) "
               f"{data['source'].get('file_name', '')}")
    click.echo(f"Trecho:        {format_hms(data['start'])} a {format_hms(data['end'])} "
               f"(relativo ao início da reunião)")
    click.echo(f"Duração:       {format_duration(data['duration_seconds'])}")
    click.echo(f"Falas:         {data['block_count']} blocos de {data['segment_count']} trechos")
    click.echo(f"Falantes ({data['speaker_count']}): {', '.join(data['speakers'])}")
    click.echo(f"Idioma:        {lang.get('code') or 'não detectado'}")
    for w in data["warnings"]:
        click.echo(f"Aviso:         {w}")


_filter_options = [
    click.option("--meeting", "--title", "meeting", default=None,
                 help="Texto no nome da reunião (título, arquivo, cliente, projeto ou assunto)."),
    click.option("--client", default=None, help="Cliente (do nome '[Cliente] - Projeto - Assunto')."),
    click.option("--project", default=None, help="Projeto (do nome '[Cliente] - Projeto - Assunto')."),
    click.option("--speaker", "speakers", multiple=True,
                 help="Falante (parte do nome; repetível, vale qualquer um)."),
    click.option("--since", default=None, metavar="AAAA-MM-DD", help="Reuniões a partir desta data."),
    click.option("--until", default=None, metavar="AAAA-MM-DD", help="Reuniões até esta data (inclusive)."),
]


def _filter_opts(func):
    for opt in reversed(_filter_options):
        func = opt(func)
    return func


def _make_filters(meeting, client, project, speakers, since, until) -> "library.Filters":
    f = library.Filters(meeting=meeting, client=client, project=project,
                        speakers=tuple(speakers), since=_parse_date_opt(since),
                        until=_parse_date_opt(until))
    if f.since and f.until and f.since > f.until:
        raise TranscriptError("--since é posterior a --until")
    return f


def _date_text(meeting_date: Optional[dict]) -> str:
    if not meeting_date or not meeting_date.get("value"):
        return "desconhecida"
    label = meeting_meta.DATE_SOURCE_LABELS.get(meeting_date.get("source"), "")
    return f"{meeting_date['value']} ({label})"


def _truncate(text: str, width: int) -> str:
    """Cut ``text`` to ``width`` terminal columns (combining accents take none)."""
    text = text or ""
    if textsearch.display_width(text) <= width:
        return text
    out, used = [], 0
    for ch in text:
        w = textsearch.display_width(ch)
        if used + w > width - 1:
            break
        out.append(ch)
        used += w
    return "".join(out) + "…"


def _pad(text: str, width: int, right: bool = False) -> str:
    gap = " " * max(0, width - textsearch.display_width(text))
    return gap + text if right else text + gap


def _print_table(headers: list[str], rows: list[list[str]], max_widths: Optional[list[int]] = None,
                 right: tuple[int, ...] = ()) -> None:
    max_widths = max_widths or [80] * len(headers)
    rows = [[_truncate(str(c), w) for c, w in zip(r, max_widths)] for r in rows]
    widths = [max([textsearch.display_width(h)] + [textsearch.display_width(r[i]) for r in rows])
              for i, h in enumerate(headers)]

    def fmt(cells):
        out = []
        for i, c in enumerate(cells):
            out.append(_pad(c, widths[i], right=i in right))
        return "  ".join(out).rstrip()

    click.echo(fmt(headers))
    click.echo("  ".join("-" * w for w in widths))
    for r in rows:
        click.echo(fmt(r))


def _report_skipped(skipped: list[dict]) -> None:
    for sk in skipped:
        click.echo(f"Aviso: ignorado {sk['path']}: {sk['reason']}", err=True)


def _date_footnotes(entries: list[dict], excluded_without_date: int) -> None:
    if any((e.get("date") or {}).get("estimated") for e in entries):
        click.echo("~ data estimada pela data de modificação do arquivo de origem "
                   "(em geral, o dia do download). Informe a data real com 'transcript import --date'.")
    if excluded_without_date:
        click.echo(f"{excluded_without_date} transcrição(ões) sem data ficaram de fora do filtro de datas.")


@transcript.command("list")
@_filter_opts
@click.option("-l", "--long", "long_", is_flag=True, help="Mostrar falantes, id e arquivo de cada reunião.")
@handle_error
def transcript_list(meeting, client, project, speakers, since, until, long_):
    """Lista as transcrições importadas: data, reunião, duração, falas e falantes."""
    f = _make_filters(meeting, client, project, speakers, since, until)
    data = library.list_entries(f)
    if _json_output:
        output(data)
        return
    _report_skipped(data["skipped"])
    entries = data["transcripts"]
    if not entries:
        if data["total_in_library"]:
            click.echo(f"Nenhuma transcrição corresponde aos filtros "
                       f"({data['total_in_library']} na biblioteca).")
        else:
            click.echo(f"Nenhuma transcrição importada em {data['library']}. "
                       f"Use 'transcript import <arquivo ou pasta>'.")
        _date_footnotes(entries, data["excluded_without_date"])
        return
    rows = []
    for e in entries:
        rows.append([
            meeting_meta.date_label(e["date"]), e["client"] or "—", e["project"] or "—",
            e["subject"] or e["title"] or "", format_hms(round(e["duration_seconds"])),
            str(e["utterance_count"]), str(e["speaker_count"]),
        ])
    if not long_:
        _print_table(["Data", "Cliente", "Projeto", "Assunto / título", "Duração", "Falas", "Falantes"],
                     rows, max_widths=[11, 18, 28, 48, 8, 6, 8], right=(4, 5, 6))
    else:
        for e, r in zip(entries, rows):
            click.echo(f"{r[0]}  {e['title']}")
            click.echo(f"    id: {e['id']}")
            if e["client"]:
                click.echo(f"    cliente: {e['client']} | projeto: {e['project']} | assunto: {e['subject']}")
            click.echo(f"    data: {_date_text(e['date'])}")
            click.echo(f"    duração: {r[4]} | falas: {r[5]} | trechos: {e['segment_count']}")
            click.echo(f"    falantes ({e['speaker_count']}): {', '.join(e['speakers'])}")
            click.echo(f"    origem: {e['source_file']}")
    click.echo(f"\n{data['count']} de {data['total_in_library']} transcrição(ões).")
    _date_footnotes(entries, data["excluded_without_date"])


def _snippet(text: str, start: int, end: int, width: int) -> str:
    """Window of ``text`` around ``[start, end)`` with the match highlighted."""
    before = max(0, start - width)
    after = min(len(text), end + width)
    if before > 0:
        sp = text.rfind(" ", before, start)
        before = sp + 1 if sp != -1 else before
    if after < len(text):
        sp = text.find(" ", end, after)
        after = sp if sp != -1 else after
    head = ("…" if before > 0 else "") + text[before:start]
    tail = text[end:after] + ("…" if after < len(text) else "")
    return head + click.style(text[start:end], bold=True, underline=True) + tail


def _speech(view: dict) -> str:
    return view.get("display_name") or UNKNOWN_SPEAKER_LABEL


@transcript.command("search")
@click.argument("query")
@_filter_opts
@click.option("-e", "--regex", is_flag=True, help="Tratar o texto como expressão regular.")
@click.option("-C", "--context", default=0, type=int, show_default=True,
              help="Falas de contexto antes e depois de cada resultado.")
@click.option("--limit", default=100, type=int, show_default=True,
              help="Máximo de resultados mostrados (0 = sem limite).")
@click.option("--full", is_flag=True, help="Mostrar a fala inteira em vez de um trecho.")
@handle_error
def transcript_search(query, meeting, client, project, speakers, since, until,
                      regex, context, limit, full):
    """Busca um texto nas falas de todas as transcrições importadas.

    Sem diferenciar maiúsculas, minúsculas e acentos ("homologacao" acha
    "Homologação"). --speaker filtra quem disse a fala encontrada.
    """
    f = _make_filters(meeting, client, project, speakers, since, until)
    data = library.search(query, f, regex=regex, context=context,
                          limit=None if limit == 0 else limit)
    if _json_output:
        output(data)
        return
    _report_skipped(data["skipped"])
    if not data["total_hits"]:
        click.echo(f"Nenhum resultado para {query!r} em {data['searched_transcripts']} transcrição(ões).")
        _date_footnotes([], data["excluded_without_date"])
        return
    click.echo(f"{data['total_hits']} fala(s) com {query!r} ({data['total_occurrences']} ocorrência(s)) "
               f"em {len(data['results'])} reunião(ões); {data['searched_transcripts']} transcrição(ões) "
               f"pesquisada(s).")
    for m in data["results"]:
        e = m["meeting"]
        name = (f"[{e['client']}] {e['project']} — {e['subject']}" if e["client"] else e["title"])
        click.echo("")
        click.echo(click.style(name, bold=True)
                   + f"  ·  {meeting_meta.date_label(e['date'])}  ·  id: {e['id']}")
        for hit in m["hits"]:
            for b in hit.get("context_before", []):
                click.echo(f"    {format_hms(b['start'])}  {_speech(b)}: "
                           f"{b['text'] if full else _truncate(b['text'], 160)}")
            first = hit["matches"][0]
            text = hit["text"]
            if full:
                shown = text
                for mt in reversed(hit["matches"]):
                    shown = (shown[:mt["start"]] + click.style(shown[mt["start"]:mt["end"]], bold=True,
                             underline=True) + shown[mt["end"]:])
            else:
                shown = _snippet(text, first["start"], first["end"], 90)
            more = f" (+{len(hit['matches']) - 1} na mesma fala)" if len(hit["matches"]) > 1 else ""
            click.echo(f"  ▸ {format_hms(hit['time'])}  {_speech(hit)}: {shown}{more}")
            for b in hit.get("context_after", []):
                click.echo(f"    {format_hms(b['start'])}  {_speech(b)}: "
                           f"{b['text'] if full else _truncate(b['text'], 160)}")
            if context:
                click.echo("    ·")
    if data["truncated"]:
        click.echo(f"\nMostrando {data['returned_hits']} de {data['total_hits']} resultados; "
                   f"use --limit para ver mais ou filtros para refinar.")
    estimated = [m["meeting"] for m in data["results"]]
    click.echo("")
    _date_footnotes(estimated, data["excluded_without_date"])


@transcript.command("current")
@handle_error
def transcript_current():
    """Mostra qual transcrição está marcada como atual."""
    path = session_mod.get_current()
    output({"current_transcript": path, "state_dir": session_mod.state_dir()},
           "Transcrição atual:" if path else "Nenhuma transcrição atual.")


# ── Stage 2 (reconnaissance): Teams web session ──────────────────
@cli.group()
def auth():
    """Sessão do Teams web num Chrome dedicado (etapa 2, reconhecimento)."""


_STATE_LABELS = {
    "no_profile": "sem perfil do Chrome da CLI (rode 'auth login')",
    "unknown": "perfil existe, mas nunca foi detectado login",
    "signed_in": "sessão ativa",
    "signed_out": "sem sessão (a página pede login)",
    "indeterminate": "não deu para decidir (página não carregou o Teams nem o login)",
    "pending": "sem sinal de login nem de sessão do Teams na página",
}


@auth.command("login")
@click.option("--timeout", default=600, show_default=True, type=int,
              help="Segundos para esperar o login terminar.")
@handle_error
def auth_login(timeout):
    """Abre o Chrome com o perfil dedicado no Teams e espera o login.

    Você digita usuário, senha e MFA na janela; a CLI não lê nem guarda nada disso.
    """
    from cli_anything.teams.browser import auth as auth_mod
    data = auth_mod.login(timeout=timeout, notify=lambda m: click.echo(m, err=_json_output))
    output(data, "Login detectado; sessão salva no perfil dedicado." if not _json_output else "")


@auth.command("status")
@click.option("--check", is_flag=True, help="Abrir o Chrome (sem janela) e conferir a sessão agora.")
@click.option("--visible", is_flag=True, help="Com --check, abrir a janela do Chrome.")
@click.option("--debug", is_flag=True,
              help="Implica --check; grava os sinais da decisão (mascarados, sem valores) em "
                   "$CLI_ANYTHING_TEAMS_HOME/diagnostics/.")
@handle_error
def auth_status(check, visible, debug):
    """Diz se há sessão válida, sem mostrar cookies nem tokens."""
    from cli_anything.teams.browser import auth as auth_mod
    data = auth_mod.status(check=check, headless=not visible, debug=debug)
    if _json_output:
        output(data)
        return
    click.echo(f"Estado:  {_STATE_LABELS.get(data['state'], data['state'])}"
               + ("" if data.get("checked_now") or data["state"] == "no_profile"
                  else " (último registro; use --check para conferir agora)"))
    click.echo(f"Perfil:  {data['profile']}"
               + (f" (em uso por {data['profile_holder']})" if data.get("profile_in_use") else ""))
    if data.get("reason"):
        click.echo(f"Leitura: {data['reason']}")
    if data.get("diagnostics_path"):
        click.echo(f"Diagnóstico: {data['diagnostics_path']}")
    if data.get("last_login_detected_at"):
        click.echo(f"Último login detectado: {data['last_login_detected_at']}")
    if data.get("launcher_interstitial"):
        click.echo("Aviso: o Teams mostrou a tela 'abrir no aplicativo'; a CLI não clica nela.")


@auth.command("logout")
@click.option("--delete", is_flag=True,
              help="Apagar o perfil arquivo por arquivo em vez de mover para a Lixeira.")
@handle_error
def auth_logout(delete):
    """Remove o perfil dedicado do Chrome (para a Lixeira, por padrão)."""
    from cli_anything.teams.browser import auth as auth_mod
    data = auth_mod.logout(delete=delete)
    if _json_output:
        output(data)
        return
    if not data["removed"]:
        click.echo("Nenhum perfil do Chrome da CLI para remover.")
    elif data["method"] == "trash":
        click.echo(f"Perfil movido para a Lixeira: {data['moved_to']}")
        click.echo("Os cookies só somem de vez quando a Lixeira for esvaziada.")
    else:
        click.echo(f"Perfil apagado ({data['files_removed']} arquivos).")


@cli.group()
def meeting():
    """Reuniões no Teams web: list, fetch (leitura da tela) e probe (reconhecimento)."""


@meeting.command("probe")
@click.argument("link", required=False)
@click.option("-o", "--output", "out", default=None,
              help="Onde gravar o relatório (padrão: $CLI_ANYTHING_TEAMS_HOME/probe/<data-hora>.json).")
@click.option("--wait", default=20, show_default=True, type=float,
              help="Segundos para a página carregar antes de examinar.")
@click.option("--headless", is_flag=True, help="Sem janela (pode se comportar diferente do uso normal).")
@click.option("--no-open-transcript", is_flag=True, help="Não abrir a aba Transcrição.")
@click.option("--no-continue-in-browser", is_flag=True,
              help="Na tela 'abrir no aplicativo', não escolher 'usar o aplicativo Web'.")
@click.option("--calendar", "calendar_title", default=None, metavar="TÍTULO",
              help="Em vez de um link: achar a reunião pelo título na agenda do Teams "
                   "(o título fica só na memória) e seguir até a recapitulação.")
@click.option("--months-back", default=3, show_default=True, type=int,
              help="Com --calendar: quantos meses voltar na agenda.")
@handle_error
def meeting_probe(link, out, wait, headless, no_open_transcript, no_continue_in_browser,
                  calendar_title, months_back):
    """Examina a página de uma reunião, recapitulação ou gravação, só lendo.

    Grava um relatório estrutural (formas e contagens, sem conteúdo da reunião).
    A única interação é abrir a aba Transcrição, se houver.
    """
    from cli_anything.teams.browser import probe as probe_mod
    if bool(link) == bool(calendar_title):
        raise TranscriptError("informe um link ou --calendar TÍTULO (um dos dois)")
    if calendar_title:
        report = probe_mod.run_calendar_probe(calendar_title, months_back=months_back, output=out,
                                              wait=wait, headless=headless,
                                              open_transcript=not no_open_transcript)
        if _json_output:
            output({"report_path": report["report_path"], "session": report["session"],
                    "calendar": report["calendar"], "summary": report["summary"]})
            return
        c = report["calendar"]
        click.echo(f"Relatório: {report['report_path']}")
        click.echo(f"Sessão: {_STATE_LABELS.get(report['session'], report['session'])}")
        click.echo(f"Agenda aberta: {'sim' if c['calendar_opened'] else 'não'}; visão: {c['view'] or '—'}; "
                   f"meses voltados: {c['steps_back']}")
        click.echo(f"Evento com o título: {'achado' if c['event_found'] else 'não achado'}"
                   + (f" ({c['event_matches']} ocorrência(s))" if c["event_found"] else ""))
        click.echo(f"Botão de recapitulação no evento: {'sim' if c['recap_button'] else 'não'}"
                   + ("; aberto" if c["recap_opened"] else ""))
        tp = report["summary"]["transcript_panel"]
        click.echo("Painel de transcrição: " + (f"{tp['utterances_loaded']} falas carregadas de "
                                                f"{tp['declared_total']} declaradas" if tp else "não encontrado"))
        return
    report = probe_mod.run_probe(link, output=out, wait=wait, headless=headless,
                                 open_transcript=not no_open_transcript,
                                 continue_in_browser=not no_continue_in_browser)
    s = report["summary"]
    if _json_output:
        output({"report_path": report["report_path"], "session": report["session"], "summary": s})
        return
    click.echo(f"Relatório: {report['report_path']}")
    click.echo(f"Sessão: {_STATE_LABELS.get(report['session'], report['session'])}")
    click.echo(f"Destino final: {report['navigation']['final_url_shape']}")
    li = report["launcher_interstitial"]
    if li.get("seen"):
        click.echo("Tela 'abrir no aplicativo': " + (
            "escolhido 'usar o aplicativo Web'" if li.get("clicked")
            else "não atravessada: " + li["reason"] if li.get("blocked_by_guard")
            else "vista, não atravessada"))
    if report.get("prejoin_screen"):
        click.echo("Tela de pré-entrada da reunião: nenhuma interação (a sonda nunca ingressa)")
    dc = s["download_control"]
    click.echo(f"Download de transcrição: {'sim' if dc['present'] else 'não encontrado'}"
               + (f" [outros botões de download: {dc['other_download_controls']}]"
                  if dc["other_download_controls"] else "")
               + (f" ({'habilitado' if dc['enabled'] else 'desabilitado'}; rótulos: {', '.join(dc['labels'])})"
                  if dc["present"] else ""))
    tp = s["transcript_panel"]
    if tp:
        click.echo(f"Painel de transcrição: {tp['utterances_loaded']} falas carregadas"
                   + (f" de {tp['declared_total']} declaradas" if tp["declared_total"] else "")
                   + (", lista virtualizada" if tp["virtualized"] else ""))
    else:
        click.echo("Painel de transcrição: não encontrado")
    h = s["media_transcripts_hypothesis"]
    click.echo(f"Requisições com cara de transcrição: {s['transcript_requests']}; "
               f"hipótese media/transcripts: {'vista' if h['seen'] else 'não vista'}")
    md = s["metadata_available"]
    click.echo("Metadados na página: " + ", ".join(k for k, v in md.items() if v) or "nenhum")


_EXIT_HELP = ("Códigos de saída: 3 sessão expirada, 4 reunião não encontrada, 5 mais de uma reunião "
              "compatível, 6 sem recapitulação, 7 sem transcrição, 8 leitura incompleta, 9 tela diferente "
              "do esperado, 10 perfil em uso, 11 tempo esgotado.")


@meeting.command("list")
@click.option("--since", required=True, metavar="AAAA-MM-DD", help="Início do intervalo.")
@click.option("--until", default=None, metavar="AAAA-MM-DD", help="Fim do intervalo (padrão: --since).")
@click.option("--no-recap-check", is_flag=True,
              help="Não abrir cada evento para ver se há recapitulação (mais rápido).")
@click.option("--timeout", default=300, show_default=True, type=int, help="Tempo limite em segundos.")
@click.option("--visible", is_flag=True, help="Mostrar a janela do Chrome (depuração).")
@handle_error
def meeting_list(since, until, no_recap_check, timeout, visible):
    """Lista os eventos da agenda do Teams num intervalo e quais têm recapitulação.

    Depende da tela do Teams web e pode quebrar se a Microsoft mudá-la.
    """
    from cli_anything.teams.browser import fetch as fetch_mod
    lo = _parse_date_opt(since)
    hi = _parse_date_opt(until) or lo
    data = fetch_mod.list_meetings(lo, hi, check_recap=not no_recap_check, timeout=timeout,
                                   headless=not visible,
                                   notify=lambda m: click.echo(m, err=True))
    if _json_output:
        output(data)
        return
    if not data["events"]:
        click.echo(f"Nenhum evento com horário entre {data['since']} e {data['until']}.")
        return
    rows = []
    for e in data["events"]:
        rec = "—" if e["recap"] is None else ("sim" if e["recap"] else "não")
        org = {True: "você", False: "outra pessoa", None: "?"}[e["organizer_is_owner"]]
        rows.append([e["date"], f"{e['start']}–{e['end']}", e["title"], rec, org])
    _print_table(["Data", "Horário", "Título", "Recap.", "Organizador"], rows,
                 max_widths=[10, 11, 70, 6, 12])
    click.echo(f"\n{data['count']} evento(s). Busque um com: {prog_name()} meeting fetch "
               f"--title \"<parte do título>\" --date AAAA-MM-DD")


@meeting.command("fetch")
@click.option("--title", required=True, help="Parte do título do evento (sem diferenciar caixa e acentos).")
@click.option("--date", "date_text", default=None, metavar="AAAA-MM-DD", help="Dia da reunião.")
@click.option("--since", default=None, metavar="AAAA-MM-DD", help="Sem saber o dia: início do intervalo.")
@click.option("--until", default=None, metavar="AAAA-MM-DD", help="Sem saber o dia: fim do intervalo.")
@click.option("--time", "at", default=None, metavar="HH:MM", help="Horário de início, para desempatar.")
@click.option("--timeout", default=600, show_default=True, type=int, help="Tempo limite total em segundos.")
@click.option("--visible", is_flag=True, help="Mostrar a janela do Chrome (depuração).")
@click.option("--allow-partial", is_flag=True,
              help="Se a leitura não for comprovada completa, gravar mesmo assim, marcada como PARCIAL.")
@_max_gap_option
@click.option("--force", is_flag=True, help="Regravar mesmo se a mesma transcrição já estiver na biblioteca.")
@click.option("--no-current", is_flag=True, help="Não marcar como transcrição atual.")
@handle_error
def meeting_fetch(title, date_text, since, until, at, timeout, visible, allow_partial, max_gap, force,
                  no_current):
    """Lê a transcrição de uma reunião pelo Teams web e grava na biblioteca.

    Acha o evento na agenda (título + dia, ou intervalo), abre a recapitulação e
    lê o painel de transcrição rolando até o fim, só lendo. Depende da tela do
    Teams web e pode quebrar; o download manual da etapa 1 continua valendo.
    """
    from cli_anything.teams.browser import fetch as fetch_mod
    res = fetch_mod.fetch_meeting(
        title, day=_parse_date_opt(date_text), since=_parse_date_opt(since), until=_parse_date_opt(until),
        at=at, timeout=timeout, headless=not visible, allow_partial=allow_partial,
        max_gap=DEFAULT_MAX_GAP if max_gap is None else max_gap,
        notify=lambda m: click.echo(m, err=True))
    ev = res["event"]
    hint = re.sub(r"[/\\]+", "_", ev.title) + ".teams-web"
    stored = library.store_document(res["doc"], hint, force=force)
    if not no_current:
        session_mod.set_current(stored["path"])
    comp = res["completeness"]
    summary = {"output": stored["path"], "id": library.entry_id(stored["path"]), "status": stored["status"],
               "status_label": library.STATUS_LABELS[stored["status"]], "reason": stored["reason"],
               "event": ev.as_dict(), "completeness": comp,
               "partial": bool(res["doc"]["meeting"].get("partial")),
               "organizer_is_owner": res["organizer_is_owner"], **tr_mod.info(stored["doc"])}
    if _json_output:
        output(summary)
        return
    verb = {"imported": "Transcrição lida e gravada", "updated": "Transcrição atualizada",
            "kept": "Transcrição mantida (a mesma já estava na biblioteca)"}[stored["status"]]
    click.echo(f"{verb}: {stored['path']}")
    click.echo(f"Reunião: {ev.start:%Y-%m-%d %H:%M}–{ev.end:%H:%M}  {ev.title}")
    click.echo(f"Falas lidas: {comp['entries_read']} de {comp['declared_total'] or '?'} "
               f"({'completa' if comp['complete'] else 'PARCIAL'}; {comp['read_seconds']} s, "
               f"{comp['scroll_steps']} rolagens)")
    click.echo(f"Blocos: {summary['block_count']}  Falantes: {summary['speaker_count']}  "
               f"Duração: {format_duration(summary['duration_seconds'])}")
    if res["organizer_is_owner"] is False:
        click.echo("Aviso: você não é o organizador. O organizador não liberou o download; "
                   "a leitura da tela deve ter o aval dele.")
    elif res["organizer_is_owner"] is None:
        click.echo("Aviso: não foi possível determinar quem organiza esta reunião.")
    if summary["partial"]:
        click.echo("ATENÇÃO: transcrição gravada como PARCIAL (--allow-partial).")


# ── REPL ─────────────────────────────────────────────────────────
@cli.command()
def repl():
    """Inicia o REPL interativo."""
    from cli_anything.teams.utils.repl_skin import ReplSkin

    global _repl_mode
    _repl_mode = True
    skin = ReplSkin("teams", version=__version__)
    skin.print_banner()
    pt_session = skin.create_prompt_session()
    commands = {
        "transcript import <arquivo|pasta>...": "Importar .vtt/.docx do Teams (um, vários ou pasta)",
        "transcript list [--client X] [--since D]": "Reuniões importadas",
        "transcript search <texto> [-C N]": "Buscar texto em todas as reuniões",
        "transcript export [-f md|txt|json]": "Exportar para o agente redigir a ata",
        "transcript speakers": "Quem falou, falas e tempo de fala",
        "transcript info": "Resumo da transcrição",
        "transcript current": "Transcrição atual",
        "auth login | status [--check] | logout": "Sessão do Teams web (etapa 2)",
        "meeting probe <link>": "Relatório estrutural da página (só leitura)",
        "meeting list --since D [--until D]": "Eventos da agenda e quais têm recapitulação",
        "meeting fetch --title T --date D [--time HH:MM]": "Ler a transcrição pelo Teams web",
        "help": "Esta ajuda",
        "quit": "Sair",
    }
    while True:
        try:
            current = session_mod.get_current()
            ctx_name = current.rsplit("/", 1)[-1] if current else ""
            line = skin.get_input(pt_session, context=ctx_name)
            if not line:
                continue
            if line.lower() in ("quit", "exit", "q"):
                skin.print_goodbye()
                break
            if line.lower() == "help":
                skin.help(commands)
                continue
            try:
                args = shlex.split(line)
            except ValueError:
                args = line.split()
            try:
                cli.main(args, standalone_mode=False)
            except SystemExit:
                pass
            except click.exceptions.UsageError as e:
                skin.warning(f"Uso incorreto: {e}")
            except click.exceptions.Abort:
                pass
        except (EOFError, KeyboardInterrupt):
            skin.print_goodbye()
            break
    _repl_mode = False


def main() -> None:
    cli()


if __name__ == "__main__":
    main()
