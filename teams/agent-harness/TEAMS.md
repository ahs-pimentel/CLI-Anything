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

## Normalized JSON (`schema: cli-anything-teams/transcript`, `schema_version: 1`)

```jsonc
{
  "schema": "cli-anything-teams/transcript", "schema_version": 1,
  "source":   {"kind": "file", "format": "vtt", "layout": "teams-vtt",
               "path": "...", "file_name": "...", "sha256": "...", "size_bytes": 0},
  "meeting":  {"title": "...", "date_text": "...", "duration_seconds": 750},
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

`segments` keeps every source piece so blocks can be regrouped later
(`--max-gap`) without the original file. Times are float seconds from the
meeting start. `talk_seconds` is the union of the speaker's intervals (overlaps
not double-counted).

## Known limits

- `.docx` layouts unverified with a real file (see above).
- Language detection is a stopword vote among pt/en/es; `null` when unsure.
- No speaker diarization repair, no text correction, no filtering of
  misrecognized words (left to the minutes agent by design).
