#!/usr/bin/env python3
"""Microsoft Teams transcript CLI: import and normalize meeting transcripts.

Stage 1 reads the transcript file downloaded from Teams (``.vtt`` or ``.docx``)
and turns it into a normalized JSON transcript ready for an agent to draft
meeting minutes. No network, authentication or browser access.

Usage:
    cli-anything-teams transcript import reuniao.vtt
    cli-anything-teams transcript info
    cli-anything-teams transcript speakers
    cli-anything-teams transcript export --format md -o ata-insumo.md
    cli-anything-teams --json transcript info reuniao.vtt
    cli-anything-teams            # interactive REPL
"""

from __future__ import annotations

import functools
import json
import shlex
import sys
from typing import Any, Optional

import click

from cli_anything.teams import __version__
from cli_anything.teams.core import export as export_mod
from cli_anything.teams.core import session as session_mod
from cli_anything.teams.core import transcript as tr_mod
from cli_anything.teams.core.model import TranscriptError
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
                click.echo(json.dumps({"error": str(e), "type": type(e).__name__}, ensure_ascii=False))
            else:
                click.echo(f"Error: {e}", err=True)
            if not _repl_mode:
                sys.exit(1)
    return wrapper


def _resolve_source(source: Optional[str]) -> str:
    """Argument -> global --transcript -> current transcript from the session."""
    path = source or _transcript_opt or session_mod.get_current()
    if not path:
        raise TranscriptError(
            "nenhuma transcrição informada: passe um arquivo (.vtt, .docx ou .json normalizado), "
            "use --transcript, ou rode 'transcript import <arquivo>' antes"
        )
    return path


# ── Main group ───────────────────────────────────────────────────
@click.group(invoke_without_command=True)
@click.option("--json", "use_json", is_flag=True, help="Saída em JSON (para agentes).")
@click.option("--transcript", "transcript_path", type=click.Path(dir_okay=False), default=None,
              help="Transcrição a usar (.json normalizado, .vtt ou .docx) no lugar da atual.")
@click.version_option(__version__, prog_name="cli-anything-teams")
@click.pass_context
def cli(ctx, use_json, transcript_path):
    """Microsoft Teams transcript CLI: importa e normaliza transcrições de reunião.

    Sem subcomando, abre o REPL interativo.
    """
    global _json_output, _transcript_opt
    _json_output = use_json
    _transcript_opt = transcript_path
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


@transcript.command("import")
@click.argument("file", type=click.Path(dir_okay=False))
@click.option("-o", "--output", "out", default=None,
              help="Onde gravar o JSON normalizado. '-' imprime o JSON completo e não grava. "
                   "Padrão: $CLI_ANYTHING_TEAMS_HOME/transcripts/<nome>.json")
@_max_gap_option
@click.option("--no-current", is_flag=True, help="Não marcar como transcrição atual.")
@handle_error
def transcript_import(file, out, max_gap, no_current):
    """Lê um .vtt ou .docx exportado do Teams e grava a transcrição normalizada."""
    doc = tr_mod.import_file(file, max_gap=DEFAULT_MAX_GAP if max_gap is None else max_gap)
    if out == "-":
        click.echo(json.dumps(doc, indent=2, ensure_ascii=False))
        return
    path = tr_mod.save_document(doc, out or session_mod.default_output_path(file))
    if not no_current:
        session_mod.set_current(path)
    summary = {"output": path, "current": not no_current, **tr_mod.info(doc)}
    output(summary, f"Transcrição importada: {path}")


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


@transcript.command("current")
@handle_error
def transcript_current():
    """Mostra qual transcrição está marcada como atual."""
    path = session_mod.get_current()
    output({"current_transcript": path, "state_dir": session_mod.state_dir()},
           "Transcrição atual:" if path else "Nenhuma transcrição atual.")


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
        "transcript import <arquivo>": "Importar .vtt/.docx do Teams",
        "transcript export [-f md|txt|json]": "Exportar para o agente redigir a ata",
        "transcript speakers": "Quem falou, falas e tempo de fala",
        "transcript info": "Resumo da transcrição",
        "transcript current": "Transcrição atual",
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
