# cli-anything-teams

CLI harness for **Microsoft Teams meeting transcripts**. It imports the
transcript file downloaded from Teams (`.vtt` or `.docx`), normalizes it
(speaker blocks with start/end times, speakers, talk time, language) and exports
text ready for an AI agent to draft meeting minutes.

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
| `transcript import <file> [-o out.json\|-] [--max-gap S] [--no-current]` | Parse `.vtt`/`.docx`, write the normalized JSON (`-o -` prints it instead) |
| `transcript export [src] -f md\|txt\|json [-o file] [--no-timestamps] [--full-names] [--max-gap S]` | Text ready for an agent to draft minutes |
| `transcript speakers [src]` | Speakers with utterance count and total talk time |
| `transcript info [src]` | Duration, utterances, speakers, origin, detected language, warnings |
| `transcript current` | Which normalized transcript is current |

`[src]` resolution: argument → global `--transcript PATH` → current transcript.
Every command accepts the global `--json` flag. Errors exit with code 1 and, in
`--json` mode, print `{"error": "...", "type": "..."}`.

State lives in `$CLI_ANYTHING_TEAMS_HOME` (default `~/.cli-anything-teams`).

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
# Optional check on a real export (only aggregate numbers are printed):
CLI_ANYTHING_TEAMS_REAL_VTT=/path/to/meeting.vtt python -m pytest cli_anything/teams/tests -k Real -s
```

See `tests/TEST.md` for the plan and results. The fixtures are synthetic.
