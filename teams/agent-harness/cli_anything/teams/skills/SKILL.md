---
name: "cli-anything-teams"
description: "Import Microsoft Teams meeting transcripts downloaded as .vtt or .docx, normalize them into speaker blocks with times, speakers and talk time, and export Markdown/text/JSON ready for an agent to draft meeting minutes. Offline; no Graph API or login."
---

# cli-anything-teams

Turns the transcript file downloaded from Microsoft Teams (`.vtt` or `.docx`)
into a normalized transcript and exports it as input for writing meeting
minutes. No network, no authentication: the user downloads the file in Teams
(*Recap* / *Transcript* → *Download*).

## Install

```bash
pip install -e teams/agent-harness      # from the CLI-Anything repo
cli-anything-teams --help
```

Python 3.10+. No other software required.

## Commands

All commands accept the global `--json` flag (machine-readable output) and
`--transcript PATH` (use this transcript instead of the current one).

| Command | Purpose |
|---|---|
| `transcript import <file.vtt\|file.docx> [-o out.json\|-] [--max-gap S] [--no-current]` | Parse and save the normalized JSON; marks it current. `-o -` prints the full JSON and saves nothing |
| `transcript export [src] --format md\|txt\|json [-o file] [--no-timestamps] [--full-names] [--max-gap S]` | Text for the minutes agent |
| `transcript speakers [src]` | Who spoke: utterances, raw segments, talk time |
| `transcript info [src]` | Duration, counts, speakers, origin, language, warnings |
| `transcript current` | Path of the current normalized transcript |

`src` may be a raw `.vtt`/`.docx` or a normalized `.json`; if omitted, the
current transcript is used. Without a subcommand the CLI opens a REPL.

## Typical agent workflow

```bash
cli-anything-teams --json transcript import "reuniao.vtt"
cli-anything-teams --json transcript info          # check speakers, warnings
cli-anything-teams transcript export --format md -o /tmp/insumo-ata.md
# read /tmp/insumo-ata.md and draft the minutes
```

Markdown output: a metadata header (origin, language, transcribed span,
duration, participants with utterance count and talk time, notes) followed by
one line per speech block: `[HH:MM:SS] Name: text`. `--no-timestamps` drops the
times. Times are relative to the meeting start.

## Agent guidance

- Always check `warnings` in `info --json`: they report repairs (missing header,
  reordered cues, orphan text) and estimated end times (`.docx`).
- Pieces of the same Teams utterance are always merged; `--max-gap` (default
  5 s) controls merging of separate utterances of the same person. Use
  `--max-gap 0` for the finest blocks.
- Speaker `name` is verbatim from Teams; `display_name` drops a ` - 1234`
  suffix. Exports use `display_name` unless `--full-names`.
- The transcript is not corrected: misrecognized words stay as-is; judge them
  from context when writing minutes.
- Errors exit with code 1; with `--json` they print `{"error": ..., "type": ...}`.

## Normalized JSON (summary)

`schema: "cli-anything-teams/transcript"`, `schema_version: 1`, `source`
(`kind: "file"`, `format`, `layout`, `file_name`, `sha256`), `meeting`,
`grouping`, `language`, `stats`, `speakers[]`, `blocks[]` (speaker,
display_name, start, end, text), `segments[]` (raw pieces for regrouping),
`warnings[]`.
