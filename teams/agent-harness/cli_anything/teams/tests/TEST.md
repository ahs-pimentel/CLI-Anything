# Microsoft Teams Transcript CLI — Plano e Resultados de Teste

## Parte 1 — Plano (escrito antes dos testes)

### Sobre as fixtures

**Todas as fixtures em `tests/fixtures/` são sintéticas.** Os nomes, matrículas e
falas foram inventados e não correspondem a pessoas nem a reuniões reais. Elas
reproduzem a *estrutura* que o Teams gera hoje:

- `.vtt`: UTF-8, linhas CRLF, cabeçalho `WEBVTT` sozinho, cada cue com uma linha de
  identificador `<guid>/<n>-<k>`, uma linha de horário `HH:MM:SS.mmm --> HH:MM:SS.mmm`
  e o texto dentro de uma única tag `<v Nome>…</v>`, muitas vezes quebrado em mais de
  uma linha; falas de uma mesma pessoa quebradas em pedaços (`/47-0`, `/47-1`);
  números de fala `<n>` fora de ordem com horários de início em ordem; falas
  sobrepostas de pessoas diferentes; nomes com sufixo ` - 1234`; transcrição que
  começa depois de `00:00:00`.
- `.docx`: os dois leiautes encontrados em fontes públicas (ver `TEAMS.md`):
  o leiaute "clássico" (`0:0:0.0 --> 0:0:1.250`, falante e texto no mesmo parágrafo
  separados por quebras de linha) e o leiaute atual ("Nome   0:03" seguido do
  parágrafo de texto, com título, data e duração no topo).

A estrutura do `.vtt` foi conferida contra um arquivo real exportado do Teams, lido
localmente e fora do repositório (nenhum conteúdo dele entra aqui). **O formato
`.docx` ainda não foi validado com um arquivo real**; ele segue o exemplo público
do projeto `endjin/TeamsTranscript` (leiaute clássico) e descrições de parsers de
código aberto (leiaute atual).

### Inventário

- `test_core.py`: ~60 testes unitários (sem subprocesso, dados sintéticos).
- `test_full_e2e.py`: ~20 testes E2E pela CLI instalada (`_resolve_cli`), mais 1
  teste opcional com arquivo real (`CLI_ANYTHING_TEAMS_REAL_VTT`), pulado quando a
  variável não está definida.

### Plano unitário (`test_core.py`)

| Módulo | O que testar | Casos-limite |
|---|---|---|
| `core/timecode.py` | `parse_vtt_timestamp`, `parse_clock`, `format_hms` | sem hora (`MM:SS.mmm`), vírgula decimal, frações curtas (`0:0:2.90`), valores inválidos |
| `core/vtt_parser.py` | leitura de cues, tags `<v>`, identificadores Teams | BOM, CRLF, CR isolado, arquivo vazio, só cabeçalho, sem cabeçalho (aviso), `NOTE`/`STYLE`, cue sem falante, várias tags `<v>` no cue, `<v.classe Nome>`, entidades HTML, quebra de linha dentro da fala, horário com configurações, fim antes do início (erro), linha de texto órfã após linha em branco (aviso) |
| `core/docx_parser.py` | extração de parágrafos e dos dois leiautes | `.docx` corrompido, sem `word/document.xml`, documento sem falas, avisos de "iniciou/started transcription" removidos e contados, metadados (título, data, duração), fim estimado |
| `core/normalizer.py` | agrupamento em blocos, falantes, estatísticas, idioma | pedaços `<n>-<k>` juntados mesmo com pausa grande, limite de pausa configurável, sobreposição de falas, cues fora de ordem reordenados com aviso, falante ausente, nome de exibição sem sufixo ` - 1234`, nomes com acento, tempo de fala sem dupla contagem |
| `core/export.py` | `md`, `txt`, `json` | cabeçalho com metadados, `[HH:MM:SS] Nome: texto`, `--no-timestamps`, nomes completos vs exibição, formato desconhecido (erro) |
| `core/session.py` / `core/transcript.py` | gravar/carregar transcrição normalizada, transcrição atual | `HOME` temporário, JSON com esquema errado (erro), arquivo inexistente (erro) |

### Plano E2E (`test_full_e2e.py`)

Todos os testes chamam o comando instalado `cli-anything-teams` via subprocesso,
sem `cwd`, com `HOME` e `CLI_ANYTHING_TEAMS_HOME` apontando para um diretório
temporário.

- `--help` e `transcript --help`.
- `--json transcript import` de `.vtt` e dos dois `.docx`: JSON válido, esquema,
  contagem de cues/blocos/falantes, arquivo gravado com `-o`.
- `transcript export --format md|txt|json`: verificação de conteúdo (cabeçalho,
  linhas `[HH:MM:SS] Nome: texto`, ausência de horário com `--no-timestamps`),
  gravação em arquivo com `-o`.
- `transcript speakers` e `transcript info` em JSON.
- Uso da transcrição atual (importar e depois exportar sem argumento).
- Erros claros: arquivo vazio, extensão não suportada, VTT sem cue, transcrição atual
  inexistente (código de saída ≠ 0 e mensagem de erro em JSON).
- REPL: `printf 'help\nquit\n' | cli-anything-teams`.

### Fluxos realistas

1. **Ata a partir do VTT** — simula: o dono baixa o VTT da reunião e pede a ata a um
   agente. Operações: `import` → `info` → `speakers` → `export --format md`.
   Verificado: participantes no cabeçalho, falas agrupadas, horários relativos à
   reunião (começando depois de zero).
2. **Ata a partir do DOCX atual** — simula: só o `.docx` está disponível.
   Operações: `import` → `export --format md --no-timestamps`. Verificado: título e
   data do cabeçalho, avisos de transcrição removidos.
3. **Reagrupamento** — simula: o agente quer blocos mais finos. Operações:
   `export --max-gap 0` vs padrão. Verificado: mais blocos com limite menor, nunca
   separando pedaços da mesma fala do Teams.
4. **Pipeline sem estado** — `export` direto sobre o arquivo bruto, sem `import`.

## Parte 2 — Resultados

Executado em 29/11/2026, macOS (Apple Silicon), Python 3.13, ambiente virtual
isolado com `pip install -e .`; `HOME` e `CLI_ANYTHING_TEAMS_HOME` temporários.

```bash
CLI_ANYTHING_FORCE_INSTALLED=1 python -m pytest cli_anything/teams/tests -v --tb=no
```

```
============================= test session starts ==============================
platform darwin -- Python 3.13.18, pytest-9.2.0, pluggy-1.7.0 -- .venv/bin/python
cli_anything/teams/tests/test_core.py::TestTimecode::test_vtt_full PASSED [  0%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_vtt_without_hours PASSED [  1%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_vtt_comma PASSED [  2%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_vtt_invalid[] PASSED [  3%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_vtt_invalid[abc] PASSED [  4%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_vtt_invalid[00:61:00.000] PASSED [  5%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_vtt_invalid[1:2] PASSED [  6%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_vtt_invalid[00:00:00.0000] PASSED [  7%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_clock_classic_short_fraction PASSED [  8%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_clock_minutes_seconds PASSED [  9%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_clock_invalid PASSED [ 10%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_format PASSED [ 11%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_fixture_structure PASSED [ 12%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_fixture_is_crlf_without_bom PASSED [ 13%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_bom_and_lf PASSED [ 14%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_lone_cr PASSED [ 15%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_empty_file PASSED [ 16%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_whitespace_and_bom_only PASSED [ 17%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_header_only PASSED [ 18%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_missing_header_warns PASSED [ 19%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_not_vtt PASSED [ 20%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_note_and_style_blocks_skipped PASSED [ 21%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_cue_without_speaker PASSED [ 22%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_cue_settings_ignored PASSED [ 23%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_end_before_start_is_error PASSED [ 24%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_bad_timestamp_is_error PASSED [ 25%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_orphan_text_appended_with_warning PASSED [ 26%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_two_lines_before_timing_is_error PASSED [ 27%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_non_utf8_is_error PASSED [ 28%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_generic_id_has_no_utterance_key PASSED [ 29%]
cli_anything/teams/tests/test_core.py::TestPayload::test_multiline_voice PASSED [ 30%]
cli_anything/teams/tests/test_core.py::TestPayload::test_voice_with_class_and_entities PASSED [ 31%]
cli_anything/teams/tests/test_core.py::TestPayload::test_multiple_voices PASSED [ 32%]
cli_anything/teams/tests/test_core.py::TestPayload::test_voice_without_close PASSED [ 33%]
cli_anything/teams/tests/test_core.py::TestPayload::test_styling_tags_removed PASSED [ 34%]
cli_anything/teams/tests/test_core.py::TestPayload::test_empty_payload PASSED [ 35%]
cli_anything/teams/tests/test_core.py::TestPayload::test_special_characters_in_name PASSED [ 36%]
cli_anything/teams/tests/test_core.py::TestDocxParser::test_extract_paragraphs_br_and_tab PASSED [ 37%]
cli_anything/teams/tests/test_core.py::TestDocxParser::test_classic_fixture PASSED [ 38%]
cli_anything/teams/tests/test_core.py::TestDocxParser::test_modern_fixture PASSED [ 39%]
cli_anything/teams/tests/test_core.py::TestDocxParser::test_modern_backwards_time_is_text PASSED [ 40%]
cli_anything/teams/tests/test_core.py::TestDocxParser::test_classic_single_line_entry PASSED [ 41%]
cli_anything/teams/tests/test_core.py::TestDocxParser::test_not_a_zip PASSED [ 42%]
cli_anything/teams/tests/test_core.py::TestDocxParser::test_zip_without_document PASSED [ 43%]
cli_anything/teams/tests/test_core.py::TestDocxParser::test_empty_document PASSED [ 44%]
cli_anything/teams/tests/test_core.py::TestDocxParser::test_unrecognized_document PASSED [ 45%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_display_name PASSED [ 46%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_same_utterance_joined_despite_long_pause PASSED [ 47%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_pause_limit PASSED [ 48%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_negative_gap_rejected PASSED [ 49%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_speaker_change_splits PASSED [ 50%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_interjection_inside_utterance PASSED [ 50%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_unknown_speakers_grouped PASSED [ 51%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_sort_out_of_order PASSED [ 52%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_talk_time_no_double_count PASSED [ 53%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_language PASSED [ 54%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_normalize_fixture PASSED [ 55%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_normalize_max_gap_zero PASSED [ 56%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_normalize_reorders_with_warning PASSED [ 57%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_regroup PASSED [ 58%]
cli_anything/teams/tests/test_core.py::TestTranscript::test_import_save_load PASSED [ 59%]
cli_anything/teams/tests/test_core.py::TestTranscript::test_unsupported_extension PASSED [ 60%]
cli_anything/teams/tests/test_core.py::TestTranscript::test_missing_file PASSED [ 61%]
cli_anything/teams/tests/test_core.py::TestTranscript::test_empty_docx_file PASSED [ 62%]
cli_anything/teams/tests/test_core.py::TestTranscript::test_load_wrong_schema PASSED [ 63%]
cli_anything/teams/tests/test_core.py::TestTranscript::test_load_invalid_json PASSED [ 64%]
cli_anything/teams/tests/test_core.py::TestTranscript::test_load_any_regroups PASSED [ 65%]
cli_anything/teams/tests/test_core.py::TestTranscript::test_info_and_speakers PASSED [ 66%]
cli_anything/teams/tests/test_core.py::TestSession::test_state_dir_env PASSED [ 67%]
cli_anything/teams/tests/test_core.py::TestSession::test_current_roundtrip PASSED [ 68%]
cli_anything/teams/tests/test_core.py::TestSession::test_default_output_path PASSED [ 69%]
cli_anything/teams/tests/test_core.py::TestExport::test_markdown PASSED [ 70%]
cli_anything/teams/tests/test_core.py::TestExport::test_markdown_without_timestamps PASSED [ 71%]
cli_anything/teams/tests/test_core.py::TestExport::test_full_names PASSED [ 72%]
cli_anything/teams/tests/test_core.py::TestExport::test_text PASSED [ 73%]
cli_anything/teams/tests/test_core.py::TestExport::test_json PASSED [ 74%]
cli_anything/teams/tests/test_core.py::TestExport::test_unknown_format PASSED [ 75%]
cli_anything/teams/tests/test_core.py::TestExport::test_unknown_speaker_label PASSED [ 76%]
cli_anything/teams/tests/test_core.py::TestExport::test_estimated_note_for_modern_docx PASSED [ 77%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_help PASSED [ 78%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_version PASSED [ 79%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_import_vtt_json PASSED [ 80%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_import_default_location_and_current PASSED [ 81%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_import_stdout PASSED [ 82%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_import_docx_classic PASSED [ 83%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_import_docx_modern PASSED [ 84%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_export_md_from_current PASSED [ 85%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_export_md_no_timestamps_to_file PASSED [ 86%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_export_txt PASSED [ 87%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_export_json PASSED [ 88%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_export_json_wrapper PASSED [ 89%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_export_regroup PASSED [ 90%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_export_full_names PASSED [ 91%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_global_transcript_option PASSED [ 92%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_speakers PASSED [ 93%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_info PASSED [ 94%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_error_empty_file PASSED [ 95%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_error_unsupported_extension PASSED [ 96%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_error_vtt_without_cues PASSED [ 97%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_error_no_current PASSED [ 98%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_repl_scripted PASSED [ 99%]
cli_anything/teams/tests/test_full_e2e.py::TestRealExport::test_real_vtt_aggregates SKIPPED [100%]
======================== 101 passed, 1 skipped in 1.70s ========================
```

### Resumo

- **101 aprovados, 0 falhos, 1 pulado** (102 coletados) em ~1,7 s.
  - `test_core.py`: 79 unitários.
  - `test_full_e2e.py`: 22 pelo comando instalado (`[_resolve_cli] Using installed
    command: …/bin/cli-anything-teams`) + 1 opcional com arquivo real.
- O teste pulado é `TestRealExport`, que só roda com `CLI_ANYTHING_TEAMS_REAL_VTT`.

### Validação com um VTT real (fora do repositório)

Rodado localmente com `CLI_ANYTHING_TEAMS_REAL_VTT` apontando para uma exportação
real do Teams (reunião de cliente; nenhum conteúdo, nome ou trecho foi copiado
para o repositório). Resultado: **aprovado**, sem erro e sem avisos; 843 cues
importados, 307 blocos com o limite padrão de 5 s (498 com `--max-gap 0`, igual
ao número de falas `<guid>/<n>` distintas), 3 falantes, 126 cues sobrepostos.
Nenhuma fala do Teams ficou dividida entre blocos, todo cue entrou em exatamente
um bloco e não sobrou tag nem quebra de linha no texto.

### Validações do plugin

- `.github/scripts/validate_root_skills.py`: **passou** (`skills/cli-anything-teams/SKILL.md`
  espelha a cópia do pacote).
- `pyflakes` em `teams_cli.py`, `core/` e `tests/`: sem apontamentos.
- `cli-anything-plugin/skill_generator.py` roda sobre o harness e lista os 5
  subcomandos de `transcript`. Atenção: ele também sobrescreve
  `cli_anything/teams/skills/SKILL.md` mesmo com `-o`; a versão escrita à mão foi
  restaurada.
- Checklist de `commands/validate.md`: estrutura, namespace PEP 420, `setup.py` com
  `find_namespace_packages`, entry point, Click com grupos, `--json`, `handle_error`,
  REPL padrão com `ReplSkin`, `TEST.md`, `TestCLISubprocess` com `_resolve_cli` sem
  `cwd`, `README.md` e `TEAMS.md` — atendidos. Desvios deliberados: não há
  `core/project.py`, undo/redo em `core/session.py` nem `utils/teams_backend.py`,
  porque a CLI só processa arquivos e não há software para invocar; os papéis ficam
  em `core/transcript.py`, `core/session.py` (transcrição atual) e `core/export.py`
  (`EXPORT_FORMATS`, `render`). A opção global se chama `--transcript` (no lugar de
  `--project`).

### Lacunas de cobertura

- **Formato `.docx` não validado com arquivo real**: os dois leiautes seguem
  fontes públicas (ver `TEAMS.md`). É o principal ponto a validar quando o dono
  tiver um `.docx` exportado.
- Texto de aviso em português ("iniciou/parou a transcrição") e o formato da data
  no `.docx` em pt-BR são suposições.
- Detecção de idioma é heurística (palavras frequentes pt/en/es).
