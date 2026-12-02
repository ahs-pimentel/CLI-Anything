# cli-anything-teams

CLI harness for **Microsoft Teams meeting transcripts**. It imports the
transcript file downloaded from Teams (`.vtt` or `.docx`), normalizes it
(speaker blocks with start/end times, speakers, talk time, language) and exports
text ready for an AI agent to draft meeting minutes. Imported transcripts form
a local library that can be listed and searched across meetings.

Stage 1 works only on downloaded files: no Microsoft Graph, no authentication,
no network, no browser, no audio. The normalized model records its origin
(`source.kind`), so later sources (browser session, local audio recording) can
produce the same format.

## Dependencies

- Python 3.10+
- No external software: the input is the file Teams already produced. To get it,
  open the meeting in Teams → *Recap*/*Transcript* → *Download* → `.vtt` or `.docx`.

## Install

```bash
cd teams/agent-harness
python3 -m venv .venv && . .venv/bin/activate
pip install -e .
cli-anything-teams --help
```

## Usage

```bash
# Import (writes ~/.cli-anything-teams/transcripts/<name>.json and marks it current)
cli-anything-teams transcript import "Reunião de planejamento.vtt"

# Batch: several files or whole folders (reimporting never duplicates)
cli-anything-teams transcript import ~/Downloads/transcricoes/
cli-anything-teams transcript import a.vtt b.vtt "[Acme] - Portal - Kickoff.vtt"
cli-anything-teams transcript import reuniao.vtt --date 2026-03-02   # real meeting date

# Library: list and search every imported meeting
cli-anything-teams transcript list
cli-anything-teams transcript list --client acme --since 2026-03-01
cli-anything-teams transcript search "homologação" --context 1
cli-anything-teams transcript search "homolog\w+ final" --regex --speaker otavio
cli-anything-teams transcript export <id-shown-by-list> -f md

# Inspect
cli-anything-teams transcript info
cli-anything-teams transcript speakers

# Export for the minutes-writing agent
cli-anything-teams transcript export --format md -o insumo-ata.md
cli-anything-teams transcript export --format md --no-timestamps
cli-anything-teams transcript export --format txt
cli-anything-teams transcript export --format json

# Stateless: every command also accepts a raw .vtt/.docx or a normalized .json
cli-anything-teams --json transcript info reuniao.docx
cli-anything-teams transcript export reuniao.vtt -f md --max-gap 2

# Interactive REPL (default without a subcommand)
cli-anything-teams
```

### Commands

| Command | What it does |
|---|---|
| `transcript import <file\|folder>... [-o out.json\|-] [--date D] [-r] [--force] [--max-gap S] [--no-current]` | Parse `.vtt`/`.docx` into the library; says `importado`/`atualizado`/`mantido` per file (`-o -` prints the JSON instead) |
| `transcript list [filters] [-l]` | Imported meetings: date, client, project, subject, duration, utterances, speakers |
| `transcript search <text> [filters] [-e] [-C N] [--limit N] [--full]` | Find text in the utterances of every imported meeting: meeting, time, speaker, excerpt |
| `transcript export [src] -f md\|txt\|json [-o file] [--no-timestamps] [--full-names] [--max-gap S]` | Text ready for an agent to draft minutes |
| `transcript speakers [src]` | Speakers with utterance count and total talk time |
| `transcript info [src]` | Duration, utterances, speakers, origin, detected language, warnings |
| `transcript current` | Which normalized transcript is current |

`[src]` resolution: argument (a path, or a library id from `transcript list`) →
global `--transcript PATH` → current transcript.

Filters for `list` and `search`: `--meeting TEXT` (also `--title`; title, file
name, client, project or subject), `--client`, `--project`, `--speaker` (repeatable;
in `search` it filters who said the matching utterance), `--since D` and
`--until D` (`YYYY-MM-DD`, inclusive). All text matching ignores case and accents
(`homologacao` finds `Homologação`); `_`, `-` and spaces are equivalent in
client/project/speaker filters. `search` is literal by default; `-e/--regex` uses
a regular expression. `-C N` shows N utterances before and after each hit.
Every command accepts the global `--json` flag. Errors exit with code 1 and, in
`--json` mode, print `{"error": "...", "type": "..."}`.

State lives in `$CLI_ANYTHING_TEAMS_HOME` (default `~/.cli-anything-teams`).

### Library, meeting date and client/project

The library is `$CLI_ANYTHING_TEAMS_HOME/transcripts/*.json`; files written with
`import -o` elsewhere are not part of it.

- **Reimport**: the same content (sha256) already in the library is `mantido`
  (nothing written); new content from the same source path, an older schema, a
  different `--max-gap` or `--date`, or `--force` make it `atualizado` in place.
  A different file with an already-used name gets a `-2` suffix. Batch import
  never changes the current transcript and exits 1 if any file failed (the others
  are still imported).
- **Ids**: the normalized file name in NFC with accents kept (macOS NFD names
  give the same id as NFC ones); ids from older versions are still accepted.
- **Date**: a Teams `.vtt` carries no date. Order: `--date` (manual) → date line
  of a modern `.docx` → modification time of the source file, recorded at import
  and shown as **estimated** (`~2026-03-02` in tables). That is usually the
  download day, not the meeting day; pass `--date` to record the real one. With
  none of these the date is unknown and date filters leave the meeting out.
- **Client / project / subject**: read from file names like
  `[Client] - Project - Subject.vtt` (spacing and prefix case may vary; a hyphen
  without spaces, as in `Metro-DF`, is not a separator). Names that do not follow
  the pattern leave the fields empty.

### Grouping

Teams splits speech into many short cues. Consecutive cues of the same speaker
are joined into one block when the pause between them is at most `--max-gap`
seconds (default **5**). Pieces of the same Teams utterance (cue ids
`<guid>/<n>-<k>` with the same `<n>`) are always joined, even when another
person's overlapping interjection falls between them.

Speaker names are kept verbatim in the JSON (`name`); `display_name` drops a
trailing registration/extension suffix such as ` - 1234`. Exports use the
display name unless `--full-names` is given.

## Tests

```bash
cd teams/agent-harness
pip install -e ".[dev]"
CLI_ANYTHING_FORCE_INSTALLED=1 python -m pytest cli_anything/teams/tests -v -s
# Library tests only
python -m pytest cli_anything/teams/tests/test_library.py -k "not Real" -v
# Optional check on a real export (only aggregate numbers are printed):
CLI_ANYTHING_TEAMS_REAL_VTT=/path/to/meeting.vtt python -m pytest cli_anything/teams/tests -k Real -s
```

See `tests/TEST.md` for the plan and results. The fixtures are synthetic.
