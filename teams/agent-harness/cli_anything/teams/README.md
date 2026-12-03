# cli-anything-teams

CLI harness for **Microsoft Teams meeting transcripts** (stage 1: downloaded
files; stage 2: Teams web session, in reconnaissance). It imports the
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

The package installs two commands for the same program: `cli-anything-teams`
and the alias `sea-teams` (same options, same data folder `~/.cli-anything-teams`).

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

## Stage 2 — Teams web session (`meeting list` / `meeting fetch`)

Stage 2 reads transcripts from Teams web with the owner's own session (no
Microsoft Graph): it finds the meeting in the Teams calendar, opens "View
recap", opens the Transcript tab and reads the virtualized transcript list by
scrolling it to the end. There is no download button in that player and its
transcript file is encrypted, so the text comes from the screen.

> **This part depends on the Teams web screen and can break whenever Microsoft
> changes it.** Downloading the `.vtt`/`.docx` by hand and running
> `transcript import` (stage 1) keeps working and remains the reference.

```bash
pip install -e ".[browser]"             # optional extra: Playwright; uses the installed Google Chrome
cli-anything-teams auth login           # opens Chrome (dedicated profile); you type password and MFA there
cli-anything-teams auth status          # last recorded state; add --check to verify now
cli-anything-teams auth status --check --debug   # verify now; write masked detection signals
cli-anything-teams meeting probe "<link of the meeting, recap or recording>"
cli-anything-teams meeting probe --calendar "<meeting title>"   # find it in the calendar instead of a link
cli-anything-teams auth logout          # moves the dedicated profile to the Trash (--delete: file by file)

# Find and read a meeting
cli-anything-teams meeting list --since 2026-11-01 --until 2026-11-30   # what has a recap
cli-anything-teams meeting fetch --title "kickoff" --date 2026-11-10 [--time 10:00]
cli-anything-teams meeting fetch --title "kickoff" --since 2026-11-01 --until 2026-11-30
```

`meeting fetch` matches part of the title (case and accents ignored) on the
given day or range; `--time` breaks ties. With more than one matching event it
lists the candidates and exits 5 without choosing. It proves the read is
complete before saving: every position `1..total` declared by the panel read
exactly once, the list's bottom reached, the last entry read being the last one,
and start times in order. Otherwise it saves nothing (exit 8) unless
`--allow-partial`, which saves the transcript flagged `meeting.partial` with a
warning. The result goes through the stage 1 normalizer (`source.kind:
browser-session`, `format: teams-web`), with the calendar's start date and time
as the meeting date (not estimated), client/project/subject from a
`[Client] - Project - Subject` title, end times estimated from the next start
(warned), and no duplicates on re-fetch. When the card shows that someone else
organizes the meeting, the output warns that the organizer did not enable the
download and that reading the screen should have their consent.

Exit codes: 1 invalid input, 2 browser unavailable or other browser error, 3 session
expired, 4 not found, 5 ambiguous, 6 no recap, 7 no
transcript, 8 incomplete read, 9 unexpected screen, 10 profile in use, 11
timeout. `--timeout`, `--visible` (debug window) and `--json` are available.
One meeting at a time, with pauses between clicks and scroll steps.

| Command | What it does |
|---|---|
| `auth login [--timeout S]` | Visible Chrome on `teams.microsoft.com` with the profile `$CLI_ANYTHING_TEAMS_HOME/chrome-profile`; waits until the session is active. Never asks for, reads or stores passwords or MFA codes |
| `auth status [--check] [--visible] [--debug]` | `no_profile` / `unknown` / `signed_in` / `signed_out` / `indeterminate`, without cookies or tokens; `--debug` writes the masked signals to `$CLI_ANYTHING_TEAMS_HOME/diagnostics/` |
| `auth logout [--delete]` | Removes the dedicated profile (Trash by default) and `auth.json` |
| `meeting probe <link> [-o file] [--wait S] [--headless] [--no-open-transcript] [--no-continue-in-browser]` | Structural, read-only report at `$CLI_ANYTHING_TEAMS_HOME/probe/<date-time>.json` |
| `meeting probe --calendar "<title>" [--months-back N]` | Same report, reaching the meeting through the Teams calendar: event → "View recap" → Transcript tab. The title stays in memory only |
| `meeting list --since D [--until D] [--no-recap-check] [--timeout S] [--visible]` | Calendar events with start/end, recap availability and whether you organize them |
| `meeting fetch --title T (--date D [--time HH:MM] \| --since D --until D) [--allow-partial] [--timeout S] [--visible] [--force] [--no-current]` | Read the whole transcript from the panel into the library |

Session detection combines the page kind (`teams.cloud.microsoft`,
`teams.microsoft.com`, launcher, login), the login form, the *names* of Teams
session cookies (`authtoken`, `skypetoken_asm`), MSAL v4 key names
(`msal.2|…|idtoken|…`) and the app shell, read in 3 stable consecutive
readings. `auth login` prints what it sees every few seconds and, after a
minute, accepts Enter as confirmation (validated against the page). A profile
held by another process fails right away and names the command; a stale lock
(dead process) is ignored. Ctrl+C closes Chrome cleanly.

The probe never joins a meeting: a guard refuses any control whose text or
accessible label means join, camera/microphone, recording, sending, accepting
or declining, editing, and the browser denies camera/microphone. A `/meet/`
link stops at Teams' launcher, because its "Continue on this browser" button is
labelled "Join the meeting from this browser".

The probe records shapes and counts only (masked URLs, `data-tid`/class
tokens, attribute names, text lengths) — never utterance text, names, titles,
full ids, cookies or tokens. Its only clicks are the "Transcript" tab and, on
Teams' "open in the app" page, "Use the web app instead". Downloads are refused
by the browser context. The user's default Chrome profile is never used.

Everything under `$CLI_ANYTHING_TEAMS_HOME` is owner-only (folders 700, files
600); an existing folder is tightened when the CLI uses it.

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
