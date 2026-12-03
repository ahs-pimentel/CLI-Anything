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
| 2 | `browser-session`: read the transcript from the logged-in web session | **implemented** (screen reading): `auth`, `meeting list`, `meeting fetch`, `meeting probe` |
| 3 | `local-audio`: local recording + speech-to-text | planned |

HARNESS.md's "use the real software" rule targets apps that render or export.
Here the software (Teams) already did the work: the transcript file *is* the
native output. There is no render step and therefore no rendering gap; the
harness is a parser/normalizer, and the E2E tests run the installed CLI on files
in Teams' real format. No `utils/<software>_backend.py` exists because there is
nothing to invoke.

Entry points: `cli-anything-teams` (repository convention) and `sea-teams`, an
alias to the same `teams_cli:main`. Usage lines and hints show the name that was
invoked (`core/progname.py`); package, module, state folder, environment
variables and schema keep the `cli-anything-teams` naming.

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
│   ├── session.py        state dir + current transcript (locked JSON save)
│   └── secure_fs.py      owner-only folders/files (700/600)
├── browser/              stage 2 (optional extra [browser])
│   ├── chrome.py         Playwright + installed Chrome, dedicated profile
│   ├── auth.py           login / status / logout, session detection
│   ├── probe.py          read-only structural probe of a meeting page
│   └── masking.py        URL/label/token masking, leak check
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
| Sign in to Teams web (stage 2) | `auth login` / `auth status [--check]` / `auth logout` |
| Describe a recap/recording page (stage 2) | `meeting probe <link>` (no `meeting fetch` yet) |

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

## Stage 2 — reconnaissance (login + read-only probe)

Goal of this phase: learn how the Teams recap/recording page behaves under
automation before writing `meeting fetch`. Only the owner can sign in (MFA).

- **Library:** Playwright (optional extra `[browser]`), `channel="chrome"`
  (installed Google Chrome, no bundled browser download) with
  `launch_persistent_context` on `$CLI_ANYTHING_TEAMS_HOME/chrome-profile`.
  Chrome ignores remote debugging on the default profile since version 136,
  so a dedicated `--user-data-dir` is required anyway; the default profile is
  never touched. The `obscura` headless browser renders Teams web blank and is
  not used. Without the extra, browser commands print the install command.
- **Session detection** (`browser/auth.py`, revised after the first real login).
  The first version looked only for MSAL v2/v3 key names (`msal.account.keys`,
  `…-idtoken-…`). Teams web now runs on `teams.cloud.microsoft` with MSAL v4,
  whose keys are `msal.2|<homeId>|login.windows.net|idtoken|…` and
  `msal.2.account.keys` (values encrypted; cookie `msal.cache.encryption`), so
  a real login stayed `pending` forever. The detector now combines:
  page kind (`chrome.host_kind`: `teams.cloud.microsoft`, `teams.microsoft.com`,
  `teams.live.com` and subdomains, launcher, login, other Microsoft, other),
  login form, **names** of Teams session cookies from the browser context
  (`authtoken`, `skypetoken_asm`, `authtoken_asm`; a signed-out profile has only
  `clocale`, `MUIDB`, `platformId`, `msal.cache.encryption`), MSAL v2–v4 key
  names, and the app shell (`data-tid` count + landmarks). `signed_in` needs a
  Teams page with no login form and a session cookie or MSAL account, in 3
  consecutive readings 2 s apart and not before 8 s; login host/form →
  `signed_out`. All open pages are read; a Teams page decides.
- **`auth status --check --debug`** writes
  `$CLI_ANYTHING_TEAMS_HOME/diagnostics/auth-<date-time>.json` (600): per
  reading, page kind, masked host/URL, counts, and *shapes* of storage keys,
  IndexedDB names and cookie names (ids → `<guid>`/`<hex>`/`<n>`/`<b64>`,
  e-mails → `<email>`, URLs inside names → `https://<host>`). No values.
- **`auth login`** prints the page kind every 10 s (no URLs). After 60 s without
  a session it explains what is missing and accepts Enter as the owner's
  confirmation, accepted only if the page is a Teams page without a login form
  and with a session cookie or the app shell (`detected_by: owner_confirmed`).
  Ctrl+C closes Chrome through Playwright (`handle_sigint=False`), so cookies
  are flushed and `SingletonLock` is removed.
- **Profile lock.** `SingletonLock` → `host-pid`. The profile counts as in use
  only if that pid is alive on this machine and is a Chrome main process with
  this `--user-data-dir` (or the lock comes from another machine). Otherwise
  the lock is stale and ignored (Chrome takes it over). When in use, every
  browser command fails at once naming the holder (walking up to a
  `cli-anything-teams …` parent) and how to free it.
- **Join guard.** `FORBIDDEN_CONTROL` (join/ingressar/participar, camera,
  microphone, allow, start/stop recording or transcription, send, reply,
  accept/decline/tentative, delete, cancel, edit, schedule, download/launch the
  app) is checked against a control's visible text **and** accessible label
  before every click (`guarded_click`). Chrome runs with
  `--deny-permission-prompts` and an init script rejects `getUserMedia`. A
  pre-join screen ("Join now") is reported (`prejoin_screen`) and nothing on it
  is touched.
- **`/meet/<id>?p=<passcode>` links** (verified with the owner's session) open
  `/dl/launcher/launcher.html`; its "Continuar neste navegador" button has the
  accessible label "Ingressar na reunião deste navegador", i.e. it starts the
  join flow. The probe stops there: a join link gives no read-only path to the
  recap. Treat such links as credentials (masked in reports).
- **Calendar mode** (`meeting probe --calendar "<title>"`, verified with the
  owner's session): the Teams calendar app (app-bar `data-tid`
  `ef56c0de-36fc-4ef8-b417-3d82ba9d073c`) embeds Outlook web
  (`outlook.office.com/hosted/calendar/view/month`). Events are
  `div[role=button]` whose accessible label contains title, start/end time and
  weekday/date (no organizer). "Ir para o mês anterior" goes back month by
  month; events were present for each of the previous 11 months. Opening an
  event shows a card with "Exibir recapitulação" (plus a join button, which
  the guard flags). "Exibir recapitulação" opens the Stream player
  (`<tenant>-my.sharepoint.com/personal/<user>/_layouts/15/streamembed.aspx`)
  with tabs "Anotações" and "Transcrição". The transcript panel is a
  virtualized Fluent `ms-List` (`role=list`); items are
  `div[role=listitem][data-transcript-entry-id][aria-setsize][aria-posinset]`
  with speaker, time and text leaves; 33 of 500 entries were in the DOM.
- **Network finding.** The player fetches
  `GET <tenant>-my.sharepoint.com/_api_cached/v2.1/drives/<driveId>/items/<itemId>/cdnmedia/transcripts`
  with signed parameters (`cTag`, `P1`–`P4`, `kid`, `transcriptkey`,
  `isformatjson=true`) and gets ~246 KB of opaque bytes (`content-type:
  application/json`, but not UTF-8, gzip, zlib or brotli; `kid` suggests a key
  id): the transcript appears to be encrypted for the player. The community
  hypothesis `…/media/transcripts/<id>/streamContent` was not seen. No transcript
  download control was found in the player.
- **Links:** `teams.microsoft.com/l/...` links first open
  `/dl/launcher/launcher.html` ("Download the app / Use the web app instead").
  The probe chooses the web app (navigation only; `--no-continue-in-browser`
  disables it) and never presses "download the app" or "start now".
- **Probe report** (`browser/probe.py`, schema `cli-anything-teams/probe` v1):
  `session`, `navigation` (masked main-frame URLs, final host),
  `launcher_interstitial`, `transcript_tab` (found/clicked), `summary`
  (download control present/enabled/labels; transcript panel: utterances in
  the DOM, declared total from `aria-setsize`/`aria-rowcount`, virtualization
  signals, container/item shapes, leaf kinds time/name_like/text; metadata
  available: document title, `<time datetime>`, date-like text, organizer
  hints, headings — presence and location only; transcript-like requests and
  the `media/transcripts/<id>/streamContent` hypothesis), per-frame details and
  network counts by masked domain.
- **Masking** (`browser/masking.py`): hosts keep Microsoft suffixes and service
  labels, tenant labels become `<tenant>`; path segments outside a route
  vocabulary become `<guid>`, `<num>`, `<id:len>` or `<seg:len>`; query values
  become their length; fragments are dropped. Labels keep interface words only
  ("baixar", "transcrição"…), other words become `…`. Tokens (`data-tid`,
  classes, ids) are kept only when they look like code. Tests run the probe on
  synthetic pages and assert that none of the invented names, utterances,
  title, ids or token appears in the report.
- **Hypothesis to verify with a real session:** the Stream/SharePoint player
  loads the transcript from
  `…/_api/v2.1/drives/<driveId>/items/<itemId>/media/transcripts/<id>/streamContent`
  (community reports, undocumented). The probe flags such requests and records
  status, content type, size and whether the body starts with `WEBVTT`.
- **Permissions:** `$CLI_ANYTHING_TEAMS_HOME` and its contents are created
  owner-only (700/600) by `core/secure_fs.py`; an existing folder is tightened
  on use. Chrome manages the files inside `chrome-profile` itself (the folder is
  700). `teams/agent-harness/.gitignore` keeps state folders out of git even if
  the state folder is placed inside the repo.

## Stage 2 — `meeting list` / `meeting fetch` (`browser/fetch.py`)

Flow, all through `guarded_click` and with pauses between actions:

1. Teams web with a stable signed-in reading (else exit 3); wait
   `WARMUP_SECONDS` (12 s) before opening the calendar. Opening it right after
   Teams loads left 2 of 11 events of a month out of the grid for good.
2. Calendar app → Outlook month view in an iframe. The page runs with a
   2400×4000 viewport so each month cell shows all its events (the default
   1280×720 hid some). Month label "<Mês> <ano>, selecionar para alterar o mês"
   tells where the grid is; "Ir para o mês anterior/seguinte" navigates.
   Direct URLs to week/day views are rewritten to month by the host, and
   switching the view mode would change a saved preference, so it is not done.
3. Event labels: `<title>, HH:MM para HH:MM, <Weekday>, DD de <Mês> de AAAA, …`
   (also `a`/`até`/`to`, and an English AM/PM form). A few seconds after the
   grid renders, Outlook prepends icon alt texts ("Ícone de reunião, ",
   "Ícone de promoção, "); they are stripped. All-day events are ignored.
4. Match: folded substring of the title in the date window; `--time` keeps the
   closest start within 30 min. Several matches → exit 5 with the candidates.
   Seen in the real calendar: two different meetings at the same hour whose
   titles share the subject.
5. Event card (`[role=dialog]`): it fills in over ~1–5 s; the CLI polls up to
   `CARD_WAIT` (12 s) for "Exibir recapitulação" and the organizer line
   ("Você é o organizador." → owner; another name → third party; none →
   unknown). No recap → exit 6.
6. "Exibir recapitulação" → Stream player; the Transcript tab is clicked; the
   panel is in the `xplatplugins.aspx` frame. No tab / no entries → exit 7.
7. Reading: scroll `#scrollToTargetTargetedFocusZone` by 70 % of its height
   per step (`SCROLL_PAUSE` 0.8 s ± jitter), collecting
   `[data-transcript-entry-id]` sub-entries with `aria-posinset`/`aria-setsize`,
   the turn header's speaker (`[class*=itemDisplayName]`) and time
   (`[id^=Header-timestamp]`, `m:ss`/`h:mm:ss`). Windows overlap; entries are
   merged by id. 8 steps without new entries → stalled.
8. Completeness (`check_completeness`): reached bottom, not stalled, positions
   `1..setsize` all present once, last position = setsize, times
   non-decreasing. Event rows ("started transcription") are dropped and counted.
9. Document: `ParseResult(format="teams-web", layout="stream-transcript-panel")`
   → stage 1 normalizer. `source = {kind: browser-session, path:
   teams-web://calendar/<start>/<hash>, sha256: <content hash>, completeness}`;
   `meeting.date` source `calendar` (not estimated), `start_time`/`end_time`,
   `catalog`, `organizer_is_owner`, `partial`. Panel ids keep the `.vtt`
   utterance key form `<guid>/<n>`. End times are estimated from the next
   start (warning); resolution is whole seconds.
10. Library: `library.store_document` de-duplicates by content hash, then by the
    meeting pseudo-path (`kept` / `updated` / `imported`).

Known fragility: every selector above comes from the current Teams/Outlook/
Stream screens (December 2026). `meeting probe` and `auth status --check
--debug` exist to re-map them when something changes.

## Known limits

- `.docx` layouts unverified with a real file (see above). The modern-layout
  detector is permissive: a generic Word document that happens to contain lines
  like `Name<TAB>12:30` can be accepted as a transcript (seen once in local
  validation with a non-Teams `.docx` in a downloads folder). Batch import shows
  the warning count per file; check `transcript info` for such entries.
- Meeting dates for `.vtt` are estimates unless given with `--date`.
- Stage 2 was verified with one signed-in tenant; other tenants, languages
  other than pt-BR, or meetings recorded by someone else may render
  differently. It reads what the screen shows: what the panel omits (exact end
  times, milliseconds) is estimated.
- Language detection is a stopword vote among pt/en/es; `null` when unsure.
- No speaker diarization repair, no text correction, no filtering of
  misrecognized words (left to the minutes agent by design).
