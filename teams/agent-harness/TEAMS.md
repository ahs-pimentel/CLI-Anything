# Microsoft Teams transcripts — harness analysis and SOP

## Scope and why there is no backend

The goal is to hand an AI agent a clean meeting transcript to draft minutes.
The Microsoft Graph route (`onlineMeeting` transcripts API) needs tenant admin
consent, which is not available, so the harness reads the files Teams already
lets any organizer/participant download. The design has three sources feeding
one normalizer:

| Stage | Source (`source.kind`) | Status |
|---|---|---|
| 1 | `file`: `.vtt` / `.docx` downloaded from Teams | **implemented** |
| 2 | `browser-session`: read the transcript from the logged-in web session | planned |
| 3 | `local-audio`: local recording + speech-to-text | planned |

HARNESS.md's "use the real software" rule targets apps that render or export.
Here the software (Teams) already did the work: the transcript file *is* the
native output. There is no render step and therefore no rendering gap; the
harness is a parser/normalizer, and the E2E tests run the installed CLI on files
in Teams' real format. No `utils/<software>_backend.py` exists because there is
nothing to invoke.

## Architecture

```
cli_anything/teams/
├── teams_cli.py          Click CLI + REPL (ReplSkin), --json, --transcript
├── core/
│   ├── model.py          Segment / ParseResult / TranscriptError, schema id
│   ├── timecode.py       timestamp parse/format
│   ├── vtt_parser.py     WebVTT (Teams) -> segments
│   ├── docx_parser.py    .docx (classic + modern layouts) -> segments
│   ├── normalizer.py     sort, group into blocks, speakers, stats, language
│   ├── transcript.py     import/load/save/validate, info, speakers
│   ├── meeting_meta.py   meeting date, [Client] - Project - Subject catalog, v1 upgrade
│   ├── textsearch.py     case/accent folding with position map, query compile
│   ├── library.py        library folder: idempotent import, list, filters, search
│   ├── export.py         md / txt / json renderers (EXPORT_FORMATS, render)
│   └── session.py        state dir + current transcript (locked JSON save)
└── utils/repl_skin.py    copied from cli-anything-plugin
```

A new source only needs a parser that returns `ParseResult(segments=[...])`.

## Command map

| Teams action | CLI |
|---|---|
| Download transcript (.vtt/.docx) | (manual, in Teams) |
| — | `transcript import <file>` |
| Read who spoke | `transcript speakers` |
| Meeting summary | `transcript info` |
| Hand to the minutes agent | `transcript export -f md` |
| Download several meetings | `transcript import <folder or files...>` |
| Browse past meetings | `transcript list [--client --project --meeting --speaker --since --until]` |
| Find what was said across meetings | `transcript search <text> [--regex] [-C N] [filters]` |

## Input formats

### `.vtt` (verified against a real export, content not stored)

- UTF-8 without BOM, CRLF line endings, `WEBVTT` header alone.
- One cue = identifier line, timing line, text. Identifier `<guid>/<n>-<k>`:
  same guid in the whole file; `<n>` is the utterance, `<k>` (0…5 seen) the piece
  Teams split it into. `<n>` values are **not** in increasing order, but start
  times are.
- Timing always `HH:MM:SS.mmm --> HH:MM:SS.mmm`, no cue settings.
- Exactly one `<v Name>…</v>` per cue, no other tags or entities; the text often
  spans several lines inside the tag (about 57% of cues in the real sample).
- About 15% of cues start before the previous one ends (overlapping speech from
  different people).
- Names may carry a ` - <digits>` suffix (registration/extension).
- Times are relative to the meeting start, not the transcript start (the real
  sample starts several minutes in).
- Misrecognized short phrases exist (e.g. stray English words); they are kept
  as-is for the minutes agent to judge.

### `.docx` (NOT yet verified against a real export)

Microsoft does not document the layout. Two layouts are parsed, both from public
sources:

1. **Classic** — sample `Artefacts/Transcripts/transcript-01.docx` in
   [endjin/TeamsTranscript](https://github.com/endjin/TeamsTranscript) (inspected
   directly): one paragraph per entry, `0:0:0.0 --> 0:0:1.250`, `<w:br/>`,
   speaker, `<w:br/>`, text. Fractions are read as decimals (`0:0:2.90` = 2.9 s);
   the sample is consistent with that reading but does not prove it.
2. **Modern** (current Teams/Stream download) — described by open-source parsers
   ([Lectheo PR #23](https://github.com/adamchok/Lectheo/pull/23),
   [saidso PR #1](https://github.com/drivenbidata/saidso/pull/1),
   [meeting-desk PR #35](https://github.com/Prathyush-KKK/meeting-desk/pull/35)):
   title, date and duration (`45m 12s`) at the top; then per turn a header line
   `Name<TAB or 2+ spaces>M:SS` followed by text paragraph(s); "X started/stopped
   transcription" notices. No end times: the end of each turn is estimated from
   the next start (flagged `end_estimated`). A header whose time goes backwards
   is treated as text. Portuguese notice wording (`iniciou/parou a transcrição`)
   and the pt-BR date line are assumptions.

Unrecognized documents fail with a clear error instead of producing a guess.

## Normalized JSON (`schema: cli-anything-teams/transcript`, `schema_version: 2`)

```jsonc
{
  "schema": "cli-anything-teams/transcript", "schema_version": 2,
  "source":   {"kind": "file", "format": "vtt", "layout": "teams-vtt",
               "path": "...", "file_name": "...", "sha256": "...", "size_bytes": 0,
               "mtime": "2026-03-02T10:00:00-03:00"},            // v2
  "meeting":  {"title": "...", "date_text": "...", "duration_seconds": 750,
               "date": {"value": "2026-03-02", "datetime": "2026-03-02T10:00:00-03:00",
                        "source": "source_mtime", "estimated": true},   // v2
               "catalog": {"client": "Acme_RJ", "project": "Portal do Aluno",
                           "subject": "Kickoff", "client_key": "acme rj",
                           "from": "file_name"}},                        // v2
  "imported_at": "2026-11-28T12:00:00+00:00",
  "grouping": {"max_gap_seconds": 5.0, "join_same_utterance": true},
  "language": {"code": "pt", "confidence": 0.82, "method": "stopwords", "words": 127},
  "stats":    {"segment_count": 14, "block_count": 9, "speaker_count": 4,
               "unknown_speaker_segments": 0, "overlapping_segments": 2,
               "start": 312.48, "end": 379.6, "duration_seconds": 67.12,
               "times_relative_to": "meeting_start", "dropped_notices": 0},
  "speakers": [{"id": "S1", "name": "Ana Lima - 1234", "display_name": "Ana Lima",
                "utterances": 3, "segments": 5, "talk_seconds": 15.0, "first_start": 312.48}],
  "blocks":   [{"index": 1, "speaker": "...", "display_name": "...", "start": 312.48,
                "end": 319.3, "end_estimated": false, "text": "...",
                "segment_count": 2, "segment_indexes": [0, 1]}],
  "segments": [{"start": 312.48, "end": 315.96, "text": "...", "speaker": "...",
                "cue_id": "<guid>/1-0", "utterance_key": "<guid>/1",
                "end_estimated": false, "line": 4}],
  "warnings": []
}
```

`first_imported_at` appears when an entry was updated by a later import.

`segments` keeps every source piece so blocks can be regrouped later
(`--max-gap`) without the original file. Times are float seconds from the
meeting start. `talk_seconds` is the union of the speaker's intervals (overlaps
not double-counted).

### Schema versions and compatibility

| Version | Adds | Read by |
|---|---|---|
| 1 | first format (stage 1) | this version (upgraded in memory) |
| 2 | `source.mtime`, `meeting.date`, `meeting.catalog`, optional `first_imported_at` | this version |

Version 2 only adds fields; nothing from v1 changed meaning. `load_document`
accepts 1 and 2. A v1 file is upgraded **in memory** (`meeting_meta.upgrade_document`,
marked `migrated_from_schema_version: 1`) and the file on disk is left as is:

- `catalog` is derived from `source.file_name`;
- `date` comes from the `.docx` header line when present, else from the source
  file's modification time **only if** `source.path` still exists with the same
  `sha256`; otherwise it is unknown (`value: null`), never guessed.

Importing the same source again rewrites the entry as v2 (status `atualizado`,
reason "esquema antigo convertido para v2"). Older CLIs (v1-only) reject v2 files
with a clear "versão de esquema não suportada" error.

## Library (list / search / batch import)

The library is every `*.json` directly inside `$CLI_ANYTHING_TEAMS_HOME/transcripts`.
`list` and `search` read it on each call (no index file): about 0.1 s for a few
real meetings; an index can be added if the library grows into the hundreds.

- **Meeting date.** Teams' `.vtt` has none. Order: `--date` (`manual`) →
  `.docx` header date (`transcript`; `03/04/2026`-style ambiguous dates are not
  used) → source file modification time (`source_mtime`, `estimated: true`). The
  modification time is recorded at import because later copies or moves may
  change it. Human output prefixes estimated dates with `~` and explains them in a
  footnote; date filters exclude undated meetings and say how many.
- **Client / project / subject.** Regex on the file stem:
  `[Client] - Project - Subject`, flexible spaces around `]` and `-`, hyphen with
  whitespace on at least one side between project and subject (so `Metro-DF`
  stays whole); the subject keeps any further ` - `. No match → all `null`.
  Filters compare a folded key (case, accents, `_`/`-`/spaces ignored) by substring.
- **Search.** Unit = utterance block. Text is folded (NFKD without combining
  marks + `casefold`) with a per-character map back to the original, so match
  spans and the excerpt refer to the original text. The hit time is the start of
  the cue that contains the match. Literal by default (whitespace runs match any
  whitespace); `--regex` applies the pattern, with accents removed from it, to the
  folded text, ignoring case.
- **Ids and Unicode.** macOS gives file names in decomposed form (NFD). Names
  are normalized to NFC before building the id, title and catalog, and the id
  keeps composed accents (`Previsão_de_Orçamentos`), the rule already used for NFC
  names. Ids typed by the user are looked up in NFC, as typed and in NFD, then by
  letters and digits only (unique match), so ids created by earlier versions from
  NFD names (`Previsa_o_de_Orc_amentos`) stay reachable. Table columns use display
  width (combining marks count zero).
- **Reimport.** Identity is the source content (`sha256`), then the source path.
  See README for the `importado`/`atualizado`/`mantido` rules.

## Known limits

- `.docx` layouts unverified with a real file (see above). The modern-layout
  detector is permissive: a generic Word document that happens to contain lines
  like `Name<TAB>12:30` can be accepted as a transcript (seen once in local
  validation with a non-Teams `.docx` in a downloads folder). Batch import shows
  the warning count per file; check `transcript info` for such entries.
- Meeting dates for `.vtt` are estimates unless given with `--date`.
- Language detection is a stopword vote among pt/en/es; `null` when unsure.
- No speaker diarization repair, no text correction, no filtering of
  misrecognized words (left to the minutes agent by design).
