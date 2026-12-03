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

---

## Parte 3 — Plano: biblioteca de transcrições (escrito antes dos testes)

Objetivo: consultar reuniões já importadas sem rede. Comandos novos
`transcript list` e `transcript search`, e `transcript import` em lote (vários
arquivos ou uma pasta). A biblioteca é a pasta `$CLI_ANYTHING_TEAMS_HOME/transcripts`.

### Fixtures novas (sintéticas)

Geradas em tempo de teste, a partir das fixtures existentes, com nomes de arquivo
inventados no padrão `[Cliente] - Projeto - Assunto`: por exemplo
`[Acme_RJ] - Portal do Aluno - Kickoff.vtt`, `[ACME_RJ]- Portal do Aluno - Revisão de requisitos.vtt`,
`[Lumen] - App de Frota - Homologação final .vtt` (espaço antes da extensão) e um
nome fora do padrão (`reuniao_solta.vtt`). Datas de modificação fixadas com
`os.utime`. Uma transcrição no esquema v1 é gravada a partir de um JSON v1 escrito
pelo próprio teste (sem campos novos), para checar compatibilidade.

### Plano unitário (`test_library.py`)

| Módulo | O que testar | Casos-limite |
|---|---|---|
| `core/meeting_meta.py` — nome do arquivo | extração de cliente, projeto e assunto | variações de espaço em volta de `]` e `-`, maiúsculas no prefixo, espaço antes da extensão, hífen dentro do projeto sem espaços (`Metro-DF`), assunto com ` - ` interno, nome sem colchetes, colchetes vazios, só cliente e projeto (sem assunto) → campos vazios |
| `core/meeting_meta.py` — data | origem e marcação de estimada | `--date` manual (não estimada), data do cabeçalho do `.docx` (pt-BR e en-US), data de modificação do arquivo (estimada), data inválida (erro), data ambígua `03/04/2026` (ignorada) |
| `core/meeting_meta.py` — esquema | leitura de v1 | documento v1 recebe catálogo e data em memória; data só vem do arquivo de origem se ele ainda existir com o mesmo `sha256`; caso contrário, sem data |
| `core/textsearch.py` | dobra de caixa e acento com mapa de posições | `homologação` casa `HOMOLOGACAO`; `ç`/`ã`; ligaduras e `ß` (expandem); regex com classe e `\s`; regex inválida → erro claro; consulta vazia → erro |
| `core/library.py` — importação | status `importado`/`atualizado`/`mantido` | mesmo arquivo duas vezes → `mantido`; conteúdo alterado no mesmo caminho → `atualizado`; mesmo conteúdo com outro nome → `mantido` (aponta a entrada existente); outro arquivo com o mesmo nome em outra pasta → entrada nova com sufixo; `--date` novo → `atualizado`; reimportar entrada v1 → `atualizado` para v2; data manual preservada ao reimportar sem `--date` |
| `core/library.py` — listagem | entradas, ordenação, filtros | ordem por data desc (sem data por último); filtros por reunião, cliente (`acme rj` casa `ACME_RJ`), projeto, falante, intervalo de datas (sem data fica de fora e é contado); JSON corrompido na pasta é pulado e relatado |
| `core/library.py` — busca | resultados com reunião, horário e falante | horário do trecho que contém a ocorrência (não só do início do bloco); contexto de N falas antes/depois sem sair da reunião; filtro de falante na fala encontrada; limite com contagem total |

### Plano E2E (acréscimos em `test_full_e2e.py`)

- `transcript import` com três arquivos e com uma pasta (`--recursive` opcional):
  resumo por arquivo, `--json` com `results` e `summary`; reimportar a pasta → tudo
  `mantido`; arquivo com erro no lote → os outros são importados e o código de saída é 1.
- `transcript list` e `--json transcript list` com filtros `--client`, `--project`,
  `--meeting`, `--speaker`, `--since/--until`; data estimada marcada com `~` e
  explicada no rodapé; `--long` mostra falantes e id.
- `transcript search` literal sem acento/caixa, `--regex`, `--context 1`,
  `--speaker`, `--limit`; nenhum resultado → saída vazia com código 0.
- `transcript export <id>` usando o id mostrado por `list`.
- Transcrição v1 colocada na biblioteca aparece em `list` e `search`.
- REPL: `transcript list` e `transcript search` pelo `stdin`.

### Fluxos realistas

5. **Consultar o histórico de um cliente** — o dono importa a pasta de downloads,
   lista as reuniões do cliente e procura um termo citado em várias reuniões.
   Operações: `import <pasta>` → `list --client` → `search <termo> --client --context 1`.
6. **Reimportar depois de baixar de novo** — `import <pasta>` duas vezes; nada
   duplica e a saída diz `mantido`.

### Validação local com dados reais (fora do repositório)

Seis VTT reais importados num `CLI_ANYTHING_TEAMS_HOME` temporário fora do
workspace. Só números agregados entram neste arquivo: transcrições listadas,
resultados de uma busca e tempo de execução.

## Parte 4 — Resultados da biblioteca

Executado em 02/12/2026, macOS (Apple Silicon), Python 3.13, ambiente virtual
isolado com `pip install -e ".[dev]"`; `HOME` e `CLI_ANYTHING_TEAMS_HOME` temporários.

```bash
CLI_ANYTHING_FORCE_INSTALLED=1 python -m pytest cli_anything/teams/tests -v --tb=no
```

```
============================= test session starts ==============================
platform darwin -- Python 3.13.18, pytest-9.2.0, pluggy-1.7.0 -- .venv/bin/python

cli_anything/teams/tests/test_core.py::TestTimecode::test_vtt_full PASSED [  0%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_vtt_without_hours PASSED [  1%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_vtt_comma PASSED [  1%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_vtt_invalid[] PASSED [  2%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_vtt_invalid[abc] PASSED [  2%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_vtt_invalid[00:61:00.000] PASSED [  3%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_vtt_invalid[1:2] PASSED [  3%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_vtt_invalid[00:00:00.0000] PASSED [  4%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_clock_classic_short_fraction PASSED [  4%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_clock_minutes_seconds PASSED [  5%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_clock_invalid PASSED [  5%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_format PASSED  [  6%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_fixture_structure PASSED [  6%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_fixture_is_crlf_without_bom PASSED [  7%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_bom_and_lf PASSED [  7%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_lone_cr PASSED [  8%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_empty_file PASSED [  8%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_whitespace_and_bom_only PASSED [  9%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_header_only PASSED [  9%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_missing_header_warns PASSED [ 10%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_not_vtt PASSED [ 10%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_note_and_style_blocks_skipped PASSED [ 11%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_cue_without_speaker PASSED [ 11%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_cue_settings_ignored PASSED [ 12%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_end_before_start_is_error PASSED [ 12%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_bad_timestamp_is_error PASSED [ 13%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_orphan_text_appended_with_warning PASSED [ 13%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_two_lines_before_timing_is_error PASSED [ 14%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_non_utf8_is_error PASSED [ 14%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_generic_id_has_no_utterance_key PASSED [ 15%]
cli_anything/teams/tests/test_core.py::TestPayload::test_multiline_voice PASSED [ 15%]
cli_anything/teams/tests/test_core.py::TestPayload::test_voice_with_class_and_entities PASSED [ 16%]
cli_anything/teams/tests/test_core.py::TestPayload::test_multiple_voices PASSED [ 16%]
cli_anything/teams/tests/test_core.py::TestPayload::test_voice_without_close PASSED [ 17%]
cli_anything/teams/tests/test_core.py::TestPayload::test_styling_tags_removed PASSED [ 17%]
cli_anything/teams/tests/test_core.py::TestPayload::test_empty_payload PASSED [ 18%]
cli_anything/teams/tests/test_core.py::TestPayload::test_special_characters_in_name PASSED [ 18%]
cli_anything/teams/tests/test_core.py::TestDocxParser::test_extract_paragraphs_br_and_tab PASSED [ 19%]
cli_anything/teams/tests/test_core.py::TestDocxParser::test_classic_fixture PASSED [ 20%]
cli_anything/teams/tests/test_core.py::TestDocxParser::test_modern_fixture PASSED [ 20%]
cli_anything/teams/tests/test_core.py::TestDocxParser::test_modern_backwards_time_is_text PASSED [ 21%]
cli_anything/teams/tests/test_core.py::TestDocxParser::test_classic_single_line_entry PASSED [ 21%]
cli_anything/teams/tests/test_core.py::TestDocxParser::test_not_a_zip PASSED [ 22%]
cli_anything/teams/tests/test_core.py::TestDocxParser::test_zip_without_document PASSED [ 22%]
cli_anything/teams/tests/test_core.py::TestDocxParser::test_empty_document PASSED [ 23%]
cli_anything/teams/tests/test_core.py::TestDocxParser::test_unrecognized_document PASSED [ 23%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_display_name PASSED [ 24%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_same_utterance_joined_despite_long_pause PASSED [ 24%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_pause_limit PASSED [ 25%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_negative_gap_rejected PASSED [ 25%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_speaker_change_splits PASSED [ 26%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_interjection_inside_utterance PASSED [ 26%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_unknown_speakers_grouped PASSED [ 27%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_sort_out_of_order PASSED [ 27%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_talk_time_no_double_count PASSED [ 28%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_language PASSED [ 28%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_normalize_fixture PASSED [ 29%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_normalize_max_gap_zero PASSED [ 29%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_normalize_reorders_with_warning PASSED [ 30%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_regroup PASSED [ 30%]
cli_anything/teams/tests/test_core.py::TestTranscript::test_import_save_load PASSED [ 31%]
cli_anything/teams/tests/test_core.py::TestTranscript::test_unsupported_extension PASSED [ 31%]
cli_anything/teams/tests/test_core.py::TestTranscript::test_missing_file PASSED [ 32%]
cli_anything/teams/tests/test_core.py::TestTranscript::test_empty_docx_file PASSED [ 32%]
cli_anything/teams/tests/test_core.py::TestTranscript::test_load_wrong_schema PASSED [ 33%]
cli_anything/teams/tests/test_core.py::TestTranscript::test_load_invalid_json PASSED [ 33%]
cli_anything/teams/tests/test_core.py::TestTranscript::test_load_any_regroups PASSED [ 34%]
cli_anything/teams/tests/test_core.py::TestTranscript::test_info_and_speakers PASSED [ 34%]
cli_anything/teams/tests/test_core.py::TestSession::test_state_dir_env PASSED [ 35%]
cli_anything/teams/tests/test_core.py::TestSession::test_current_roundtrip PASSED [ 35%]
cli_anything/teams/tests/test_core.py::TestSession::test_default_output_path PASSED [ 36%]
cli_anything/teams/tests/test_core.py::TestExport::test_markdown PASSED  [ 36%]
cli_anything/teams/tests/test_core.py::TestExport::test_markdown_without_timestamps PASSED [ 37%]
cli_anything/teams/tests/test_core.py::TestExport::test_full_names PASSED [ 37%]
cli_anything/teams/tests/test_core.py::TestExport::test_text PASSED      [ 38%]
cli_anything/teams/tests/test_core.py::TestExport::test_json PASSED      [ 38%]
cli_anything/teams/tests/test_core.py::TestExport::test_unknown_format PASSED [ 39%]
cli_anything/teams/tests/test_core.py::TestExport::test_unknown_speaker_label PASSED [ 40%]
cli_anything/teams/tests/test_core.py::TestExport::test_estimated_note_for_modern_docx PASSED [ 40%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_help PASSED [ 41%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_version PASSED [ 41%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_import_vtt_json PASSED [ 42%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_import_default_location_and_current PASSED [ 42%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_import_stdout PASSED [ 43%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_import_docx_classic PASSED [ 43%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_import_docx_modern PASSED [ 44%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_export_md_from_current PASSED [ 44%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_export_md_no_timestamps_to_file PASSED [ 45%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_export_txt PASSED [ 45%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_export_json PASSED [ 46%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_export_json_wrapper PASSED [ 46%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_export_regroup PASSED [ 47%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_export_full_names PASSED [ 47%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_global_transcript_option PASSED [ 48%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_speakers PASSED [ 48%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_info PASSED [ 49%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_error_empty_file PASSED [ 49%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_error_unsupported_extension PASSED [ 50%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_error_vtt_without_cues PASSED [ 50%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_error_no_current PASSED [ 51%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_repl_scripted PASSED [ 51%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_import_folder_and_reimport PASSED [ 52%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_import_several_files_with_one_bad PASSED [ 52%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_import_single_status_and_date PASSED [ 53%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_output_option_rejected_in_batch PASSED [ 53%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_list_json_and_filters PASSED [ 54%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_list_human_table PASSED [ 54%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_list_empty PASSED [ 55%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_export_by_id PASSED [ 55%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_search_json PASSED [ 56%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_search_human PASSED [ 56%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_v1_transcript_listed_and_searched PASSED [ 57%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_repl_list_and_search PASSED [ 57%]
cli_anything/teams/tests/test_full_e2e.py::TestRealExport::test_real_vtt_aggregates SKIPPED [ 58%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_pattern[[Acme_RJ] - Portal do Aluno - Kickoff.vtt-expected0] PASSED [ 58%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_pattern[[ACME_RJ]- Portal do Aluno - Revis\xe3o.vtt-expected1] PASSED [ 59%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_pattern[[ Acme_RJ ]  -  Portal  do Aluno  -  Kickoff .vtt-expected2] PASSED [ 60%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_pattern[[acme_rj]-Portal do Aluno - Kickoff.docx-expected3] PASSED [ 60%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_pattern[[Lumen] - Metro-DF - Valida\xe7\xe3o.vtt-expected4] PASSED [ 61%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_pattern[[Lumen] - App - Sprint 3 - parte 2.vtt-expected5] PASSED [ 61%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_pattern[[Lumen] - App -Sprint 3.vtt-expected6] PASSED [ 62%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_not_pattern_leaves_fields_empty[reuniao_solta.vtt] PASSED [ 62%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_not_pattern_leaves_fields_empty[Acme - Portal - Kickoff.vtt] PASSED [ 63%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_not_pattern_leaves_fields_empty[[] - Portal - Kickoff.vtt] PASSED [ 63%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_not_pattern_leaves_fields_empty[[Acme] - Portal do Aluno.vtt] PASSED [ 64%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_not_pattern_leaves_fields_empty[[Acme] - Metro-DF.vtt] PASSED [ 64%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_not_pattern_leaves_fields_empty[[Acme] Portal - Kickoff.vtt] PASSED [ 65%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_not_pattern_leaves_fields_empty[] PASSED [ 65%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_client_key_unifies_case_and_separators PASSED [ 66%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_date_arg PASSED [ 66%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_date_text[3 de outubro de 2026, 14:00-expected0] PASSED [ 67%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_date_text[3 de mar\xe7o de 2026-expected1] PASSED [ 67%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_date_text[October 3, 2026, 2:00PM-expected2] PASSED [ 68%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_date_text[3 October 2026-expected3] PASSED [ 68%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_date_text[2026-10-03-expected4] PASSED [ 69%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_date_text[25/04/2026 10:00-expected5] PASSED [ 69%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_date_text[4/25/2026 10:00 AM-expected6] PASSED [ 70%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_date_text[03/04/2026-None] PASSED [ 70%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_date_text[31 de fevereiro de 2026-None] PASSED [ 71%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_date_text[sem data aqui-None] PASSED [ 71%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_date_text[None-None] PASSED [ 72%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_vtt_date_is_estimated_from_mtime PASSED [ 72%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_manual_date_wins PASSED [ 73%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_docx_header_date PASSED [ 73%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_unknown_date PASSED [ 74%]
cli_anything/teams/tests/test_library.py::TestSchemaV1::test_upgrade_with_source_present PASSED [ 74%]
cli_anything/teams/tests/test_library.py::TestSchemaV1::test_upgrade_without_source_has_no_date PASSED [ 75%]
cli_anything/teams/tests/test_library.py::TestSchemaV1::test_upgrade_with_changed_source_has_no_date PASSED [ 75%]
cli_anything/teams/tests/test_library.py::TestSchemaV1::test_unsupported_version PASSED [ 76%]
cli_anything/teams/tests/test_library.py::TestTextSearch::test_fold PASSED [ 76%]
cli_anything/teams/tests/test_library.py::TestTextSearch::test_literal_ignores_case_and_accents PASSED [ 77%]
cli_anything/teams/tests/test_library.py::TestTextSearch::test_literal_whitespace_and_special_chars PASSED [ 77%]
cli_anything/teams/tests/test_library.py::TestTextSearch::test_expanding_characters_keep_positions PASSED [ 78%]
cli_anything/teams/tests/test_library.py::TestTextSearch::test_regex PASSED [ 78%]
cli_anything/teams/tests/test_library.py::TestTextSearch::test_regex_empty_matches_ignored PASSED [ 79%]
cli_anything/teams/tests/test_library.py::TestTextSearch::test_errors PASSED [ 80%]
cli_anything/teams/tests/test_library.py::TestImport::test_import_then_kept PASSED [ 80%]
cli_anything/teams/tests/test_library.py::TestImport::test_changed_content_same_path_updates PASSED [ 81%]
cli_anything/teams/tests/test_library.py::TestImport::test_same_content_other_name_is_kept PASSED [ 81%]
cli_anything/teams/tests/test_library.py::TestImport::test_same_name_other_folder_other_content_is_new_entry PASSED [ 82%]
cli_anything/teams/tests/test_library.py::TestImport::test_date_change_updates_and_manual_date_is_preserved PASSED [ 82%]
cli_anything/teams/tests/test_library.py::TestImport::test_max_gap_kept_unless_given PASSED [ 83%]
cli_anything/teams/tests/test_library.py::TestImport::test_v1_entry_is_upgraded_on_reimport PASSED [ 83%]
cli_anything/teams/tests/test_library.py::TestImport::test_explicit_output_bypasses_library PASSED [ 84%]
cli_anything/teams/tests/test_library.py::TestImport::test_collect_sources PASSED [ 84%]
cli_anything/teams/tests/test_library.py::TestList::test_all_sorted_newest_first PASSED [ 85%]
cli_anything/teams/tests/test_library.py::TestList::test_undated_last PASSED [ 85%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters0-2] PASSED [ 86%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters1-2] PASSED [ 86%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters2-1] PASSED [ 87%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters3-2] PASSED [ 87%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters4-1] PASSED [ 88%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters5-1] PASSED [ 88%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters6-1] PASSED [ 89%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters7-1] PASSED [ 89%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters8-1] PASSED [ 90%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters9-3] PASSED [ 90%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters10-4] PASSED [ 91%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters11-3] PASSED [ 91%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters12-2] PASSED [ 92%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters13-1] PASSED [ 92%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters14-1] PASSED [ 93%]
cli_anything/teams/tests/test_library.py::TestList::test_date_filter_excludes_and_counts_undated PASSED [ 93%]
cli_anything/teams/tests/test_library.py::TestList::test_broken_file_is_skipped PASSED [ 94%]
cli_anything/teams/tests/test_library.py::TestList::test_empty_library PASSED [ 94%]
cli_anything/teams/tests/test_library.py::TestList::test_resolve_id PASSED [ 95%]
cli_anything/teams/tests/test_library.py::TestSearch::test_accent_and_case_insensitive PASSED [ 95%]
cli_anything/teams/tests/test_library.py::TestSearch::test_hit_has_meeting_time_speaker PASSED [ 96%]
cli_anything/teams/tests/test_library.py::TestSearch::test_time_of_segment_inside_block PASSED [ 96%]
cli_anything/teams/tests/test_library.py::TestSearch::test_context PASSED [ 97%]
cli_anything/teams/tests/test_library.py::TestSearch::test_filters PASSED [ 97%]
cli_anything/teams/tests/test_library.py::TestSearch::test_regex PASSED  [ 98%]
cli_anything/teams/tests/test_library.py::TestSearch::test_limit PASSED  [ 98%]
cli_anything/teams/tests/test_library.py::TestSearch::test_no_hits_and_errors PASSED [ 99%]
cli_anything/teams/tests/test_library.py::TestSearch::test_v1_transcript_is_searched PASSED [100%]

======================== 194 passed, 1 skipped in 3.05s ========================
```

### Resumo

- **194 aprovados, 0 falhos, 1 pulado** (195 coletados) em ~3 s.
  - `test_core.py`: 79 unitários (etapa 1, sem mudança).
  - `test_library.py`: 81 unitários novos (catálogo pelo nome, data da reunião,
    esquema v1, dobra de caixa/acento, importação idempotente, `list`, `search`).
  - `test_full_e2e.py`: 22 da etapa 1 + 12 novos em `TestLibraryCLI`, todos pelo
    comando instalado, + 1 opcional com arquivo real (`TestRealExport`, pulado sem
    `CLI_ANYTHING_TEAMS_REAL_VTT`).
- Os testes da etapa 1 passaram sem alteração de asserções; o arquivo E2E só
  ganhou a classe base `_CLIHarness` (ambiente isolado e helpers) para ser
  reaproveitada por `TestLibraryCLI`.

### Validação local com seis VTT reais (fora do repositório)

Seis exportações reais do Teams importadas num `CLI_ANYTHING_TEAMS_HOME`
temporário fora do workspace. Só números agregados; nenhum nome, trecho ou
arquivo foi copiado para cá.

| Verificação | Resultado |
|---|---|
| `import` em lote dos 6 arquivos | 6 importados, 0 erros, 0 avisos, 0,17 s |
| mesmo `import` de novo | 6 mantidos, nada duplicado, 0,15 s |
| `list` | 6 de 6 transcrições, 0,05 s; 1.423 falas e 5.306 trechos no total; 3 a 7 falantes |
| cliente/projeto/assunto extraídos do nome | 6 de 6 (prefixos com caixa e espaçamento diferentes unificados num só cliente pelo filtro `--client`) |
| datas | 6 de 6 estimadas pela data de modificação (nenhum VTT traz data) |
| `search "homologação"`, `"homologacao"` e `"HOMOLOGAÇÃO"` | mesmo resultado nas três: 5 falas em 2 reuniões, ~0,12 s |
| `search "homolog\w+" --regex` | 6 falas em 2 reuniões, ~0,12 s |
| arquivos regravados como esquema v1 | `list` mostra os 6 (com data, pois a origem existe com o mesmo `sha256`); `search` acha as mesmas 5 falas; reimportar converte os 6 para v2 (`atualizado`) |
| `TestRealExport` com um dos VTT | aprovado |

### Lacunas de cobertura

- A data do `.docx` (pt-BR e en-US) segue os formatos supostos para o leiaute
  atual; sem arquivo real para confirmar.
- A data de modificação é a do arquivo no disco: em geral o dia do download.
  Por isso aparece como estimada e o `--date` existe.
- Um `.docx` que não é transcrição do Teams, mas tem linhas parecidas com
  `Nome<TAB>12:30`, pode ser aceito pelo leiaute atual (visto uma vez, ao importar
  uma pasta de downloads com outros documentos). Ver `TEAMS.md` → Known limits.
- `list` e `search` leem todos os JSON a cada chamada; sem índice. Medido em
  ~0,1 s para seis reuniões reais.

## Parte 5 — Correção: nomes de arquivo com acentos decompostos (NFD)

### Defeito

No macOS os nomes de arquivo chegam em NFD (letra + acento combinante). O id
gerado trocava o acento combinante por `_` (`Previsa_o_de_Orc_amentos`), enquanto um
nome em NFC mantinha o acento: ids inconsistentes. As tabelas de `import` e `list`
desalinhavam porque a largura contava os code points combinantes.

### Regra adotada

- **Id = nome em NFC, acentos mantidos** (`Previsão_de_Orçamentos`). Escolhida por ser
  a regra que já valia para nomes em NFC: ids existentes desses arquivos não mudam,
  e o id continua legível em português.
- Título, cliente, projeto e assunto vindos do nome são gravados em NFC; `list`
  também mostra em NFC entradas antigas gravadas em NFD.
- Id pedido pelo usuário (`export <id>`, `info <id>`…) é procurado em NFC, como
  digitado e em NFD; sem acerto exato, aceita a única entrada com as mesmas letras e
  dígitos (sem acento, caixa e separadores). Assim ids antigos (`Previsa_o…`) e a
  forma nova acham a mesma entrada.
- Reimportar um arquivo já importado com id antigo não duplica: a identidade é o
  `sha256` do conteúdo (e o caminho de origem, comparado em NFC).
- Largura de coluna = largura de exibição (acento combinante 0, caractere largo 2).
- Busca e filtros não mudaram (já comparavam texto dobrado).

### Testes acrescentados

`test_library.py::TestUnicodeNames` (11, nomes construídos com
`unicodedata.normalize` no teste) e
`test_full_e2e.py::TestLibraryCLI::test_nfd_and_nfc_names_align_and_share_id`:
id e campos em NFC para entrada NFD e NFC; mesmo id para as duas formas; `resolve_id`
com id em NFD e NFC; entrada no formato antigo acessível pelo id antigo e pelo novo;
reimportação da entrada antiga (por nome NFD e NFC) sem duplicar; `list` em NFC;
filtros e busca inalterados; largura de exibição; coluna "Duração" alinhada na
tabela de `list` com um nome NFD.

### Resultado

```
============================= test session starts ==============================
platform darwin -- Python 3.13.18, pytest-9.2.0, pluggy-1.7.0 -- .venv/bin/python

cli_anything/teams/tests/test_core.py::TestTimecode::test_vtt_full PASSED [  0%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_vtt_without_hours PASSED [  0%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_vtt_comma PASSED [  1%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_vtt_invalid[] PASSED [  1%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_vtt_invalid[abc] PASSED [  2%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_vtt_invalid[00:61:00.000] PASSED [  2%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_vtt_invalid[1:2] PASSED [  3%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_vtt_invalid[00:00:00.0000] PASSED [  3%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_clock_classic_short_fraction PASSED [  4%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_clock_minutes_seconds PASSED [  4%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_clock_invalid PASSED [  5%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_format PASSED  [  5%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_fixture_structure PASSED [  6%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_fixture_is_crlf_without_bom PASSED [  6%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_bom_and_lf PASSED [  7%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_lone_cr PASSED [  7%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_empty_file PASSED [  8%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_whitespace_and_bom_only PASSED [  8%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_header_only PASSED [  9%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_missing_header_warns PASSED [  9%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_not_vtt PASSED [ 10%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_note_and_style_blocks_skipped PASSED [ 10%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_cue_without_speaker PASSED [ 11%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_cue_settings_ignored PASSED [ 11%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_end_before_start_is_error PASSED [ 12%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_bad_timestamp_is_error PASSED [ 12%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_orphan_text_appended_with_warning PASSED [ 13%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_two_lines_before_timing_is_error PASSED [ 13%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_non_utf8_is_error PASSED [ 14%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_generic_id_has_no_utterance_key PASSED [ 14%]
cli_anything/teams/tests/test_core.py::TestPayload::test_multiline_voice PASSED [ 15%]
cli_anything/teams/tests/test_core.py::TestPayload::test_voice_with_class_and_entities PASSED [ 15%]
cli_anything/teams/tests/test_core.py::TestPayload::test_multiple_voices PASSED [ 16%]
cli_anything/teams/tests/test_core.py::TestPayload::test_voice_without_close PASSED [ 16%]
cli_anything/teams/tests/test_core.py::TestPayload::test_styling_tags_removed PASSED [ 16%]
cli_anything/teams/tests/test_core.py::TestPayload::test_empty_payload PASSED [ 17%]
cli_anything/teams/tests/test_core.py::TestPayload::test_special_characters_in_name PASSED [ 17%]
cli_anything/teams/tests/test_core.py::TestDocxParser::test_extract_paragraphs_br_and_tab PASSED [ 18%]
cli_anything/teams/tests/test_core.py::TestDocxParser::test_classic_fixture PASSED [ 18%]
cli_anything/teams/tests/test_core.py::TestDocxParser::test_modern_fixture PASSED [ 19%]
cli_anything/teams/tests/test_core.py::TestDocxParser::test_modern_backwards_time_is_text PASSED [ 19%]
cli_anything/teams/tests/test_core.py::TestDocxParser::test_classic_single_line_entry PASSED [ 20%]
cli_anything/teams/tests/test_core.py::TestDocxParser::test_not_a_zip PASSED [ 20%]
cli_anything/teams/tests/test_core.py::TestDocxParser::test_zip_without_document PASSED [ 21%]
cli_anything/teams/tests/test_core.py::TestDocxParser::test_empty_document PASSED [ 21%]
cli_anything/teams/tests/test_core.py::TestDocxParser::test_unrecognized_document PASSED [ 22%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_display_name PASSED [ 22%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_same_utterance_joined_despite_long_pause PASSED [ 23%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_pause_limit PASSED [ 23%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_negative_gap_rejected PASSED [ 24%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_speaker_change_splits PASSED [ 24%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_interjection_inside_utterance PASSED [ 25%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_unknown_speakers_grouped PASSED [ 25%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_sort_out_of_order PASSED [ 26%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_talk_time_no_double_count PASSED [ 26%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_language PASSED [ 27%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_normalize_fixture PASSED [ 27%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_normalize_max_gap_zero PASSED [ 28%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_normalize_reorders_with_warning PASSED [ 28%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_regroup PASSED [ 29%]
cli_anything/teams/tests/test_core.py::TestTranscript::test_import_save_load PASSED [ 29%]
cli_anything/teams/tests/test_core.py::TestTranscript::test_unsupported_extension PASSED [ 30%]
cli_anything/teams/tests/test_core.py::TestTranscript::test_missing_file PASSED [ 30%]
cli_anything/teams/tests/test_core.py::TestTranscript::test_empty_docx_file PASSED [ 31%]
cli_anything/teams/tests/test_core.py::TestTranscript::test_load_wrong_schema PASSED [ 31%]
cli_anything/teams/tests/test_core.py::TestTranscript::test_load_invalid_json PASSED [ 32%]
cli_anything/teams/tests/test_core.py::TestTranscript::test_load_any_regroups PASSED [ 32%]
cli_anything/teams/tests/test_core.py::TestTranscript::test_info_and_speakers PASSED [ 33%]
cli_anything/teams/tests/test_core.py::TestSession::test_state_dir_env PASSED [ 33%]
cli_anything/teams/tests/test_core.py::TestSession::test_current_roundtrip PASSED [ 33%]
cli_anything/teams/tests/test_core.py::TestSession::test_default_output_path PASSED [ 34%]
cli_anything/teams/tests/test_core.py::TestExport::test_markdown PASSED  [ 34%]
cli_anything/teams/tests/test_core.py::TestExport::test_markdown_without_timestamps PASSED [ 35%]
cli_anything/teams/tests/test_core.py::TestExport::test_full_names PASSED [ 35%]
cli_anything/teams/tests/test_core.py::TestExport::test_text PASSED      [ 36%]
cli_anything/teams/tests/test_core.py::TestExport::test_json PASSED      [ 36%]
cli_anything/teams/tests/test_core.py::TestExport::test_unknown_format PASSED [ 37%]
cli_anything/teams/tests/test_core.py::TestExport::test_unknown_speaker_label PASSED [ 37%]
cli_anything/teams/tests/test_core.py::TestExport::test_estimated_note_for_modern_docx PASSED [ 38%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_help PASSED [ 38%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_version PASSED [ 39%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_import_vtt_json PASSED [ 39%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_import_default_location_and_current PASSED [ 40%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_import_stdout PASSED [ 40%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_import_docx_classic PASSED [ 41%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_import_docx_modern PASSED [ 41%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_export_md_from_current PASSED [ 42%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_export_md_no_timestamps_to_file PASSED [ 42%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_export_txt PASSED [ 43%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_export_json PASSED [ 43%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_export_json_wrapper PASSED [ 44%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_export_regroup PASSED [ 44%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_export_full_names PASSED [ 45%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_global_transcript_option PASSED [ 45%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_speakers PASSED [ 46%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_info PASSED [ 46%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_error_empty_file PASSED [ 47%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_error_unsupported_extension PASSED [ 47%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_error_vtt_without_cues PASSED [ 48%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_error_no_current PASSED [ 48%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_repl_scripted PASSED [ 49%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_import_folder_and_reimport PASSED [ 49%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_import_several_files_with_one_bad PASSED [ 50%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_import_single_status_and_date PASSED [ 50%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_output_option_rejected_in_batch PASSED [ 50%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_list_json_and_filters PASSED [ 51%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_list_human_table PASSED [ 51%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_list_empty PASSED [ 52%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_export_by_id PASSED [ 52%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_search_json PASSED [ 53%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_search_human PASSED [ 53%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_v1_transcript_listed_and_searched PASSED [ 54%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_nfd_and_nfc_names_align_and_share_id PASSED [ 54%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_repl_list_and_search PASSED [ 55%]
cli_anything/teams/tests/test_full_e2e.py::TestRealExport::test_real_vtt_aggregates SKIPPED [ 55%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_pattern[[Acme_RJ] - Portal do Aluno - Kickoff.vtt-expected0] PASSED [ 56%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_pattern[[ACME_RJ]- Portal do Aluno - Revis\xe3o.vtt-expected1] PASSED [ 56%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_pattern[[ Acme_RJ ]  -  Portal  do Aluno  -  Kickoff .vtt-expected2] PASSED [ 57%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_pattern[[acme_rj]-Portal do Aluno - Kickoff.docx-expected3] PASSED [ 57%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_pattern[[Lumen] - Metro-DF - Valida\xe7\xe3o.vtt-expected4] PASSED [ 58%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_pattern[[Lumen] - App - Sprint 3 - parte 2.vtt-expected5] PASSED [ 58%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_pattern[[Lumen] - App -Sprint 3.vtt-expected6] PASSED [ 59%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_not_pattern_leaves_fields_empty[reuniao_solta.vtt] PASSED [ 59%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_not_pattern_leaves_fields_empty[Acme - Portal - Kickoff.vtt] PASSED [ 60%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_not_pattern_leaves_fields_empty[[] - Portal - Kickoff.vtt] PASSED [ 60%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_not_pattern_leaves_fields_empty[[Acme] - Portal do Aluno.vtt] PASSED [ 61%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_not_pattern_leaves_fields_empty[[Acme] - Metro-DF.vtt] PASSED [ 61%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_not_pattern_leaves_fields_empty[[Acme] Portal - Kickoff.vtt] PASSED [ 62%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_not_pattern_leaves_fields_empty[] PASSED [ 62%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_client_key_unifies_case_and_separators PASSED [ 63%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_date_arg PASSED [ 63%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_date_text[3 de outubro de 2026, 14:00-expected0] PASSED [ 64%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_date_text[3 de mar\xe7o de 2026-expected1] PASSED [ 64%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_date_text[October 3, 2026, 2:00PM-expected2] PASSED [ 65%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_date_text[3 October 2026-expected3] PASSED [ 65%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_date_text[2026-10-03-expected4] PASSED [ 66%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_date_text[25/04/2026 10:00-expected5] PASSED [ 66%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_date_text[4/25/2026 10:00 AM-expected6] PASSED [ 66%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_date_text[03/04/2026-None] PASSED [ 67%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_date_text[31 de fevereiro de 2026-None] PASSED [ 67%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_date_text[sem data aqui-None] PASSED [ 68%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_date_text[None-None] PASSED [ 68%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_vtt_date_is_estimated_from_mtime PASSED [ 69%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_manual_date_wins PASSED [ 69%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_docx_header_date PASSED [ 70%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_unknown_date PASSED [ 70%]
cli_anything/teams/tests/test_library.py::TestSchemaV1::test_upgrade_with_source_present PASSED [ 71%]
cli_anything/teams/tests/test_library.py::TestSchemaV1::test_upgrade_without_source_has_no_date PASSED [ 71%]
cli_anything/teams/tests/test_library.py::TestSchemaV1::test_upgrade_with_changed_source_has_no_date PASSED [ 72%]
cli_anything/teams/tests/test_library.py::TestSchemaV1::test_unsupported_version PASSED [ 72%]
cli_anything/teams/tests/test_library.py::TestTextSearch::test_fold PASSED [ 73%]
cli_anything/teams/tests/test_library.py::TestTextSearch::test_literal_ignores_case_and_accents PASSED [ 73%]
cli_anything/teams/tests/test_library.py::TestTextSearch::test_literal_whitespace_and_special_chars PASSED [ 74%]
cli_anything/teams/tests/test_library.py::TestTextSearch::test_expanding_characters_keep_positions PASSED [ 74%]
cli_anything/teams/tests/test_library.py::TestTextSearch::test_regex PASSED [ 75%]
cli_anything/teams/tests/test_library.py::TestTextSearch::test_regex_empty_matches_ignored PASSED [ 75%]
cli_anything/teams/tests/test_library.py::TestTextSearch::test_errors PASSED [ 76%]
cli_anything/teams/tests/test_library.py::TestImport::test_import_then_kept PASSED [ 76%]
cli_anything/teams/tests/test_library.py::TestImport::test_changed_content_same_path_updates PASSED [ 77%]
cli_anything/teams/tests/test_library.py::TestImport::test_same_content_other_name_is_kept PASSED [ 77%]
cli_anything/teams/tests/test_library.py::TestImport::test_same_name_other_folder_other_content_is_new_entry PASSED [ 78%]
cli_anything/teams/tests/test_library.py::TestImport::test_date_change_updates_and_manual_date_is_preserved PASSED [ 78%]
cli_anything/teams/tests/test_library.py::TestImport::test_max_gap_kept_unless_given PASSED [ 79%]
cli_anything/teams/tests/test_library.py::TestImport::test_v1_entry_is_upgraded_on_reimport PASSED [ 79%]
cli_anything/teams/tests/test_library.py::TestImport::test_explicit_output_bypasses_library PASSED [ 80%]
cli_anything/teams/tests/test_library.py::TestImport::test_collect_sources PASSED [ 80%]
cli_anything/teams/tests/test_library.py::TestList::test_all_sorted_newest_first PASSED [ 81%]
cli_anything/teams/tests/test_library.py::TestList::test_undated_last PASSED [ 81%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters0-2] PASSED [ 82%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters1-2] PASSED [ 82%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters2-1] PASSED [ 83%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters3-2] PASSED [ 83%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters4-1] PASSED [ 83%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters5-1] PASSED [ 84%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters6-1] PASSED [ 84%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters7-1] PASSED [ 85%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters8-1] PASSED [ 85%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters9-3] PASSED [ 86%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters10-4] PASSED [ 86%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters11-3] PASSED [ 87%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters12-2] PASSED [ 87%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters13-1] PASSED [ 88%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters14-1] PASSED [ 88%]
cli_anything/teams/tests/test_library.py::TestList::test_date_filter_excludes_and_counts_undated PASSED [ 89%]
cli_anything/teams/tests/test_library.py::TestList::test_broken_file_is_skipped PASSED [ 89%]
cli_anything/teams/tests/test_library.py::TestList::test_empty_library PASSED [ 90%]
cli_anything/teams/tests/test_library.py::TestList::test_resolve_id PASSED [ 90%]
cli_anything/teams/tests/test_library.py::TestSearch::test_accent_and_case_insensitive PASSED [ 91%]
cli_anything/teams/tests/test_library.py::TestSearch::test_hit_has_meeting_time_speaker PASSED [ 91%]
cli_anything/teams/tests/test_library.py::TestSearch::test_time_of_segment_inside_block PASSED [ 92%]
cli_anything/teams/tests/test_library.py::TestSearch::test_context PASSED [ 92%]
cli_anything/teams/tests/test_library.py::TestSearch::test_filters PASSED [ 93%]
cli_anything/teams/tests/test_library.py::TestSearch::test_regex PASSED  [ 93%]
cli_anything/teams/tests/test_library.py::TestSearch::test_limit PASSED  [ 94%]
cli_anything/teams/tests/test_library.py::TestSearch::test_no_hits_and_errors PASSED [ 94%]
cli_anything/teams/tests/test_library.py::TestSearch::test_v1_transcript_is_searched PASSED [ 95%]
cli_anything/teams/tests/test_library.py::TestUnicodeNames::test_strings_really_differ PASSED [ 95%]
cli_anything/teams/tests/test_library.py::TestUnicodeNames::test_id_and_fields_are_nfc[[O\u0301tica_SP] - Previsa\u0303o de Orc\u0327amentos - Reunia\u0303o de alinhamento.vtt] PASSED [ 96%]
cli_anything/teams/tests/test_library.py::TestUnicodeNames::test_id_and_fields_are_nfc[[\xd3tica_SP] - Previs\xe3o de Or\xe7amentos - Reuni\xe3o de alinhamento.vtt] PASSED [ 96%]
cli_anything/teams/tests/test_library.py::TestUnicodeNames::test_both_forms_give_same_id PASSED [ 97%]
cli_anything/teams/tests/test_library.py::TestUnicodeNames::test_resolve_id_accepts_both_forms PASSED [ 97%]
cli_anything/teams/tests/test_library.py::TestUnicodeNames::test_legacy_id_still_accessible PASSED [ 98%]
cli_anything/teams/tests/test_library.py::TestUnicodeNames::test_reimport_of_legacy_entry_is_not_duplicated PASSED [ 98%]
cli_anything/teams/tests/test_library.py::TestUnicodeNames::test_list_shows_nfc_for_legacy_entry PASSED [ 99%]
cli_anything/teams/tests/test_library.py::TestUnicodeNames::test_search_and_filters_unchanged PASSED [ 99%]
cli_anything/teams/tests/test_library.py::TestUnicodeNames::test_display_width PASSED [100%]

======================== 205 passed, 1 skipped in 3.50s ========================
```

- **205 aprovados, 0 falhos, 1 pulado** (206 coletados): 79 + 92 unitários
  (`test_core.py` + `test_library.py`), 34 E2E pelo comando instalado, 1 opcional
  com arquivo real (pulado sem `CLI_ANYTHING_TEAMS_REAL_VTT`).

### Validação local com os seis VTT reais (fora do repositório; só agregados)

| Verificação | Resultado |
|---|---|
| nomes em NFD entre os 6 | 3 |
| ids gerados | 6 de 6 em NFC, nenhum com acento quebrado |
| entradas renomeadas para o id antigo (3 diferentes do novo) e reimportação | 6 mantidos, 6 arquivos na biblioteca (sem duplicata) |
| acesso por `info <id>` | 6 de 6 pelo id antigo e 6 de 6 pelo novo |
| tabela de `list` | 6 linhas, coluna "Duração" na mesma posição em todas |
| tabela do `import` em lote | coluna "ID" alinhada |
| `search "homologação"` / sem acento / maiúsculas | 5 falas em 2 reuniões nas três formas (igual à Parte 4) |
| filtro `--project` com termo em NFD e sem acento | 1 reunião em cada |

---

## Parte 6 — Plano: etapa 2, reconhecimento (escrito antes dos testes)

Objetivo desta fase: login do dono num Chrome dedicado e uma sonda **só de
leitura** que descreve a página de recapitulação/gravação do Teams sem gravar
conteúdo da reunião. `meeting fetch` ainda não existe.

Ninguém consegue fazer login nos testes (MFA do dono). Tudo o que depende de
sessão é testado sobre páginas **sintéticas locais**, servidas por um
`http.server` em `127.0.0.1` com nomes, falas e títulos inventados.

### Plano unitário (`test_browser.py`, sem navegador)

| Módulo | O que testar | Casos-limite |
|---|---|---|
| `core/secure_fs.py` | pastas 700 e arquivos 600 | pasta nova; pasta existente 755 corrigida; arquivos já gravados 644 corrigidos; `import`, `session.json` e biblioteca gravados com 600 |
| `browser/masking.py` — URL | domínio e caminho mascarados | locatário em `<x>-my.sharepoint.com` e `<x>.sharepoint.com`, domínios da Microsoft conhecidos mantidos, domínio desconhecido, GUID, números, ids base64 (`b!…`), segmentos com e-mail, valores de query, fragmento descartado, hipótese `media/transcripts/…/streamContent` reconhecida |
| `browser/masking.py` — rótulos | só vocabulário de interface | "Baixar transcrição" mantido; título ou nome de pessoa no rótulo trocado por `…`; contagem de palavras mascaradas |
| `browser/masking.py` — varredura | `find_leaks` sobre o relatório | qualquer string de entrada proibida (nomes, falas, título, id completo) detectada |
| `browser/chrome.py` | extra ausente | mensagem com `pip install "cli-anything-teams[browser]"` quando `playwright` não importa; caminho do perfil em `$CLI_ANYTHING_TEAMS_HOME/chrome-profile` |
| `browser/auth.py` | estado sem navegador | sem perfil → `no_profile`; perfil sem registro de login → `unknown`; `logout` move o perfil para a Lixeira (HOME temporário) e não toca em nada fora da pasta da CLI |

### Plano com o Chrome instalado (`test_browser.py`, pulado sem Playwright/Chrome)

- Chrome abre com o perfil dedicado (pasta criada com 700) e fecha.
- `auth status --check` sobre uma página local que redireciona para uma página
  de login sintética → estado `signed_out`.
- `meeting probe` sobre três páginas sintéticas:
  1. recapitulação com aba "Transcrição", botão "Baixar" (habilitado e
     desabilitado), painel virtualizado (`aria-setsize` > itens no DOM) e uma
     requisição `/_api/v2.1/drives/<id>/items/<id>/media/transcripts/<guid>/streamContent`
     que devolve um VTT sintético;
  2. página sem painel nem botão;
  3. página que redireciona para o login → relatório com `session: "signed_out"`.
- Em todos: o relatório não contém nenhuma das strings sintéticas proibidas
  (`find_leaks` vazio), é gravado com 600 fora do repositório, e a sonda não
  clica em nada além da aba de transcrição (a página sintética conta cliques em
  botões "perigosos" e o teste exige zero).

### E2E (`test_full_e2e.py`)

- `auth --help`, `meeting --help`; `--json auth status` sem perfil;
  `auth logout` sem perfil (nada a fazer, código 0).
- Sem o extra: `meeting probe` com `CLI_ANYTHING_TEAMS_DISABLE_BROWSER=1` →
  mensagem de instalação e código 1.
- Permissões: `transcript import` cria `$CLI_ANYTHING_TEAMS_HOME` com 700 e o JSON
  com 600.

## Parte 7 — Resultados da etapa 2 (reconhecimento)

Executado em 02/12/2026, macOS (Apple Silicon), Python 3.13, ambiente virtual
isolado com `pip install -e ".[dev,browser]"` (Playwright 1.65) e o Google Chrome
158 instalado; `HOME` e `CLI_ANYTHING_TEAMS_HOME` temporários. Os testes com
navegador abrem o Chrome sem janela com perfis temporários e o fecham ao final.

```bash
CLI_ANYTHING_FORCE_INSTALLED=1 python -m pytest cli_anything/teams/tests -v --tb=short
```

```
============================= test session starts ==============================
platform darwin -- Python 3.13.18, pytest-9.2.0, pluggy-1.7.0 -- .venv/bin/python

cli_anything/teams/tests/test_browser.py::TestPermissions::test_new_state_is_private PASSED [  0%]
cli_anything/teams/tests/test_browser.py::TestPermissions::test_existing_state_is_tightened PASSED [  0%]
cli_anything/teams/tests/test_browser.py::TestPermissions::test_chrome_profile_files_left_alone PASSED [  1%]
cli_anything/teams/tests/test_browser.py::TestPermissions::test_output_outside_state_not_forced PASSED [  1%]
cli_anything/teams/tests/test_browser.py::TestMasking::test_host[teams.microsoft.com-teams.microsoft.com] PASSED [  2%]
cli_anything/teams/tests/test_browser.py::TestMasking::test_host[login.microsoftonline.com-login.microsoftonline.com] PASSED [  2%]
cli_anything/teams/tests/test_browser.py::TestMasking::test_host[acmesynthetic-my.sharepoint.com-<tenant>-my.sharepoint.com] PASSED [  2%]
cli_anything/teams/tests/test_browser.py::TestMasking::test_host[acmesynthetic.sharepoint.com-<tenant>.sharepoint.com] PASSED [  3%]
cli_anything/teams/tests/test_browser.py::TestMasking::test_host[statics.teams.cdn.office.net-statics.teams.cdn.office.net] PASSED [  3%]
cli_anything/teams/tests/test_browser.py::TestMasking::test_host[example.org-<other-domain>] PASSED [  4%]
cli_anything/teams/tests/test_browser.py::TestMasking::test_host[127.0.0.1-<local>] PASSED [  4%]
cli_anything/teams/tests/test_browser.py::TestMasking::test_url_hypothesis_path PASSED [  4%]
cli_anything/teams/tests/test_browser.py::TestMasking::test_url_personal_site_and_numbers PASSED [  5%]
cli_anything/teams/tests/test_browser.py::TestMasking::test_url_unknown_segments PASSED [  5%]
cli_anything/teams/tests/test_browser.py::TestMasking::test_safe_label PASSED [  6%]
cli_anything/teams/tests/test_browser.py::TestMasking::test_safe_token[transcript-list-True] PASSED [  6%]
cli_anything/teams/tests/test_browser.py::TestMasking::test_safe_token[fui-Button-True] PASSED [  6%]
cli_anything/teams/tests/test_browser.py::TestMasking::test_safe_token[aria-setsize-True] PASSED [  7%]
cli_anything/teams/tests/test_browser.py::TestMasking::test_safe_token[item-3f2a9c1e-7b4d-False] PASSED [  7%]
cli_anything/teams/tests/test_browser.py::TestMasking::test_safe_token[19:abc@thread-False] PASSED [  8%]
cli_anything/teams/tests/test_browser.py::TestMasking::test_safe_token[xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx-False] PASSED [  8%]
cli_anything/teams/tests/test_browser.py::TestMasking::test_safe_token[user12345-False] PASSED [  8%]
cli_anything/teams/tests/test_browser.py::TestMasking::test_find_leaks PASSED [  9%]
cli_anything/teams/tests/test_browser.py::TestMasking::test_transcript_request_hint PASSED [  9%]
cli_anything/teams/tests/test_browser.py::TestAuthOffline::test_profile_path_is_inside_state PASSED [ 10%]
cli_anything/teams/tests/test_browser.py::TestAuthOffline::test_status_no_profile PASSED [ 10%]
cli_anything/teams/tests/test_browser.py::TestAuthOffline::test_status_profile_without_login PASSED [ 10%]
cli_anything/teams/tests/test_browser.py::TestAuthOffline::test_classify PASSED [ 11%]
cli_anything/teams/tests/test_browser.py::TestAuthOffline::test_logout_to_trash PASSED [ 11%]
cli_anything/teams/tests/test_browser.py::TestAuthOffline::test_logout_delete_per_file PASSED [ 12%]
cli_anything/teams/tests/test_browser.py::TestAuthOffline::test_logout_refuses_open_profile PASSED [ 12%]
cli_anything/teams/tests/test_browser.py::TestAuthOffline::test_missing_extra_message PASSED [ 12%]
cli_anything/teams/tests/test_browser.py::TestWithChrome::test_profile_opens_private_and_closes PASSED [ 13%]
cli_anything/teams/tests/test_browser.py::TestWithChrome::test_status_check_signed_out_and_in PASSED [ 13%]
cli_anything/teams/tests/test_browser.py::TestWithChrome::test_probe_recap_page PASSED [ 14%]
cli_anything/teams/tests/test_browser.py::TestWithChrome::test_probe_empty_page_and_login_redirect PASSED [ 14%]
cli_anything/teams/tests/test_browser.py::TestWithChrome::test_probe_goes_through_launcher_page PASSED [ 14%]
cli_anything/teams/tests/test_browser.py::TestWithChrome::test_probe_rejects_plain_http_remote PASSED [ 15%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_vtt_full PASSED [ 15%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_vtt_without_hours PASSED [ 16%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_vtt_comma PASSED [ 16%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_vtt_invalid[] PASSED [ 16%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_vtt_invalid[abc] PASSED [ 17%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_vtt_invalid[00:61:00.000] PASSED [ 17%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_vtt_invalid[1:2] PASSED [ 18%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_vtt_invalid[00:00:00.0000] PASSED [ 18%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_clock_classic_short_fraction PASSED [ 18%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_clock_minutes_seconds PASSED [ 19%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_clock_invalid PASSED [ 19%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_format PASSED  [ 20%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_fixture_structure PASSED [ 20%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_fixture_is_crlf_without_bom PASSED [ 20%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_bom_and_lf PASSED [ 21%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_lone_cr PASSED [ 21%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_empty_file PASSED [ 22%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_whitespace_and_bom_only PASSED [ 22%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_header_only PASSED [ 22%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_missing_header_warns PASSED [ 23%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_not_vtt PASSED [ 23%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_note_and_style_blocks_skipped PASSED [ 24%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_cue_without_speaker PASSED [ 24%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_cue_settings_ignored PASSED [ 24%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_end_before_start_is_error PASSED [ 25%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_bad_timestamp_is_error PASSED [ 25%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_orphan_text_appended_with_warning PASSED [ 26%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_two_lines_before_timing_is_error PASSED [ 26%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_non_utf8_is_error PASSED [ 26%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_generic_id_has_no_utterance_key PASSED [ 27%]
cli_anything/teams/tests/test_core.py::TestPayload::test_multiline_voice PASSED [ 27%]
cli_anything/teams/tests/test_core.py::TestPayload::test_voice_with_class_and_entities PASSED [ 28%]
cli_anything/teams/tests/test_core.py::TestPayload::test_multiple_voices PASSED [ 28%]
cli_anything/teams/tests/test_core.py::TestPayload::test_voice_without_close PASSED [ 28%]
cli_anything/teams/tests/test_core.py::TestPayload::test_styling_tags_removed PASSED [ 29%]
cli_anything/teams/tests/test_core.py::TestPayload::test_empty_payload PASSED [ 29%]
cli_anything/teams/tests/test_core.py::TestPayload::test_special_characters_in_name PASSED [ 30%]
cli_anything/teams/tests/test_core.py::TestDocxParser::test_extract_paragraphs_br_and_tab PASSED [ 30%]
cli_anything/teams/tests/test_core.py::TestDocxParser::test_classic_fixture PASSED [ 30%]
cli_anything/teams/tests/test_core.py::TestDocxParser::test_modern_fixture PASSED [ 31%]
cli_anything/teams/tests/test_core.py::TestDocxParser::test_modern_backwards_time_is_text PASSED [ 31%]
cli_anything/teams/tests/test_core.py::TestDocxParser::test_classic_single_line_entry PASSED [ 32%]
cli_anything/teams/tests/test_core.py::TestDocxParser::test_not_a_zip PASSED [ 32%]
cli_anything/teams/tests/test_core.py::TestDocxParser::test_zip_without_document PASSED [ 32%]
cli_anything/teams/tests/test_core.py::TestDocxParser::test_empty_document PASSED [ 33%]
cli_anything/teams/tests/test_core.py::TestDocxParser::test_unrecognized_document PASSED [ 33%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_display_name PASSED [ 34%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_same_utterance_joined_despite_long_pause PASSED [ 34%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_pause_limit PASSED [ 34%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_negative_gap_rejected PASSED [ 35%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_speaker_change_splits PASSED [ 35%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_interjection_inside_utterance PASSED [ 36%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_unknown_speakers_grouped PASSED [ 36%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_sort_out_of_order PASSED [ 36%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_talk_time_no_double_count PASSED [ 37%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_language PASSED [ 37%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_normalize_fixture PASSED [ 38%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_normalize_max_gap_zero PASSED [ 38%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_normalize_reorders_with_warning PASSED [ 38%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_regroup PASSED [ 39%]
cli_anything/teams/tests/test_core.py::TestTranscript::test_import_save_load PASSED [ 39%]
cli_anything/teams/tests/test_core.py::TestTranscript::test_unsupported_extension PASSED [ 40%]
cli_anything/teams/tests/test_core.py::TestTranscript::test_missing_file PASSED [ 40%]
cli_anything/teams/tests/test_core.py::TestTranscript::test_empty_docx_file PASSED [ 40%]
cli_anything/teams/tests/test_core.py::TestTranscript::test_load_wrong_schema PASSED [ 41%]
cli_anything/teams/tests/test_core.py::TestTranscript::test_load_invalid_json PASSED [ 41%]
cli_anything/teams/tests/test_core.py::TestTranscript::test_load_any_regroups PASSED [ 42%]
cli_anything/teams/tests/test_core.py::TestTranscript::test_info_and_speakers PASSED [ 42%]
cli_anything/teams/tests/test_core.py::TestSession::test_state_dir_env PASSED [ 42%]
cli_anything/teams/tests/test_core.py::TestSession::test_current_roundtrip PASSED [ 43%]
cli_anything/teams/tests/test_core.py::TestSession::test_default_output_path PASSED [ 43%]
cli_anything/teams/tests/test_core.py::TestExport::test_markdown PASSED  [ 44%]
cli_anything/teams/tests/test_core.py::TestExport::test_markdown_without_timestamps PASSED [ 44%]
cli_anything/teams/tests/test_core.py::TestExport::test_full_names PASSED [ 44%]
cli_anything/teams/tests/test_core.py::TestExport::test_text PASSED      [ 45%]
cli_anything/teams/tests/test_core.py::TestExport::test_json PASSED      [ 45%]
cli_anything/teams/tests/test_core.py::TestExport::test_unknown_format PASSED [ 46%]
cli_anything/teams/tests/test_core.py::TestExport::test_unknown_speaker_label PASSED [ 46%]
cli_anything/teams/tests/test_core.py::TestExport::test_estimated_note_for_modern_docx PASSED [ 46%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_help PASSED [ 47%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_version PASSED [ 47%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_import_vtt_json PASSED [ 48%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_import_default_location_and_current PASSED [ 48%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_import_stdout PASSED [ 48%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_import_docx_classic PASSED [ 49%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_import_docx_modern PASSED [ 49%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_export_md_from_current PASSED [ 50%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_export_md_no_timestamps_to_file PASSED [ 50%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_export_txt PASSED [ 51%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_export_json PASSED [ 51%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_export_json_wrapper PASSED [ 51%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_export_regroup PASSED [ 52%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_export_full_names PASSED [ 52%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_global_transcript_option PASSED [ 53%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_speakers PASSED [ 53%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_info PASSED [ 53%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_error_empty_file PASSED [ 54%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_error_unsupported_extension PASSED [ 54%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_error_vtt_without_cues PASSED [ 55%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_error_no_current PASSED [ 55%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_repl_scripted PASSED [ 55%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_import_folder_and_reimport PASSED [ 56%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_import_several_files_with_one_bad PASSED [ 56%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_import_single_status_and_date PASSED [ 57%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_output_option_rejected_in_batch PASSED [ 57%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_list_json_and_filters PASSED [ 57%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_list_human_table PASSED [ 58%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_list_empty PASSED [ 58%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_export_by_id PASSED [ 59%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_search_json PASSED [ 59%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_search_human PASSED [ 59%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_v1_transcript_listed_and_searched PASSED [ 60%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_nfd_and_nfc_names_align_and_share_id PASSED [ 60%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_repl_list_and_search PASSED [ 61%]
cli_anything/teams/tests/test_full_e2e.py::TestStage2CLI::test_help PASSED [ 61%]
cli_anything/teams/tests/test_full_e2e.py::TestStage2CLI::test_status_and_logout_without_profile PASSED [ 61%]
cli_anything/teams/tests/test_full_e2e.py::TestStage2CLI::test_missing_extra PASSED [ 62%]
cli_anything/teams/tests/test_full_e2e.py::TestStage2CLI::test_state_permissions PASSED [ 62%]
cli_anything/teams/tests/test_full_e2e.py::TestStage2CLI::test_probe_synthetic_page PASSED [ 63%]
cli_anything/teams/tests/test_full_e2e.py::TestRealExport::test_real_vtt_aggregates SKIPPED [ 63%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_pattern[[Acme_RJ] - Portal do Aluno - Kickoff.vtt-expected0] PASSED [ 63%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_pattern[[ACME_RJ]- Portal do Aluno - Revis\xe3o.vtt-expected1] PASSED [ 64%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_pattern[[ Acme_RJ ]  -  Portal  do Aluno  -  Kickoff .vtt-expected2] PASSED [ 64%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_pattern[[acme_rj]-Portal do Aluno - Kickoff.docx-expected3] PASSED [ 65%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_pattern[[Lumen] - Metro-DF - Valida\xe7\xe3o.vtt-expected4] PASSED [ 65%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_pattern[[Lumen] - App - Sprint 3 - parte 2.vtt-expected5] PASSED [ 65%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_pattern[[Lumen] - App -Sprint 3.vtt-expected6] PASSED [ 66%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_not_pattern_leaves_fields_empty[reuniao_solta.vtt] PASSED [ 66%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_not_pattern_leaves_fields_empty[Acme - Portal - Kickoff.vtt] PASSED [ 67%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_not_pattern_leaves_fields_empty[[] - Portal - Kickoff.vtt] PASSED [ 67%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_not_pattern_leaves_fields_empty[[Acme] - Portal do Aluno.vtt] PASSED [ 67%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_not_pattern_leaves_fields_empty[[Acme] - Metro-DF.vtt] PASSED [ 68%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_not_pattern_leaves_fields_empty[[Acme] Portal - Kickoff.vtt] PASSED [ 68%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_not_pattern_leaves_fields_empty[] PASSED [ 69%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_client_key_unifies_case_and_separators PASSED [ 69%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_date_arg PASSED [ 69%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_date_text[3 de outubro de 2026, 14:00-expected0] PASSED [ 70%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_date_text[3 de mar\xe7o de 2026-expected1] PASSED [ 70%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_date_text[October 3, 2026, 2:00PM-expected2] PASSED [ 71%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_date_text[3 October 2026-expected3] PASSED [ 71%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_date_text[2026-10-03-expected4] PASSED [ 71%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_date_text[25/04/2026 10:00-expected5] PASSED [ 72%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_date_text[4/25/2026 10:00 AM-expected6] PASSED [ 72%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_date_text[03/04/2026-None] PASSED [ 73%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_date_text[31 de fevereiro de 2026-None] PASSED [ 73%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_date_text[sem data aqui-None] PASSED [ 73%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_date_text[None-None] PASSED [ 74%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_vtt_date_is_estimated_from_mtime PASSED [ 74%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_manual_date_wins PASSED [ 75%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_docx_header_date PASSED [ 75%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_unknown_date PASSED [ 75%]
cli_anything/teams/tests/test_library.py::TestSchemaV1::test_upgrade_with_source_present PASSED [ 76%]
cli_anything/teams/tests/test_library.py::TestSchemaV1::test_upgrade_without_source_has_no_date PASSED [ 76%]
cli_anything/teams/tests/test_library.py::TestSchemaV1::test_upgrade_with_changed_source_has_no_date PASSED [ 77%]
cli_anything/teams/tests/test_library.py::TestSchemaV1::test_unsupported_version PASSED [ 77%]
cli_anything/teams/tests/test_library.py::TestTextSearch::test_fold PASSED [ 77%]
cli_anything/teams/tests/test_library.py::TestTextSearch::test_literal_ignores_case_and_accents PASSED [ 78%]
cli_anything/teams/tests/test_library.py::TestTextSearch::test_literal_whitespace_and_special_chars PASSED [ 78%]
cli_anything/teams/tests/test_library.py::TestTextSearch::test_expanding_characters_keep_positions PASSED [ 79%]
cli_anything/teams/tests/test_library.py::TestTextSearch::test_regex PASSED [ 79%]
cli_anything/teams/tests/test_library.py::TestTextSearch::test_regex_empty_matches_ignored PASSED [ 79%]
cli_anything/teams/tests/test_library.py::TestTextSearch::test_errors PASSED [ 80%]
cli_anything/teams/tests/test_library.py::TestImport::test_import_then_kept PASSED [ 80%]
cli_anything/teams/tests/test_library.py::TestImport::test_changed_content_same_path_updates PASSED [ 81%]
cli_anything/teams/tests/test_library.py::TestImport::test_same_content_other_name_is_kept PASSED [ 81%]
cli_anything/teams/tests/test_library.py::TestImport::test_same_name_other_folder_other_content_is_new_entry PASSED [ 81%]
cli_anything/teams/tests/test_library.py::TestImport::test_date_change_updates_and_manual_date_is_preserved PASSED [ 82%]
cli_anything/teams/tests/test_library.py::TestImport::test_max_gap_kept_unless_given PASSED [ 82%]
cli_anything/teams/tests/test_library.py::TestImport::test_v1_entry_is_upgraded_on_reimport PASSED [ 83%]
cli_anything/teams/tests/test_library.py::TestImport::test_explicit_output_bypasses_library PASSED [ 83%]
cli_anything/teams/tests/test_library.py::TestImport::test_collect_sources PASSED [ 83%]
cli_anything/teams/tests/test_library.py::TestList::test_all_sorted_newest_first PASSED [ 84%]
cli_anything/teams/tests/test_library.py::TestList::test_undated_last PASSED [ 84%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters0-2] PASSED [ 85%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters1-2] PASSED [ 85%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters2-1] PASSED [ 85%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters3-2] PASSED [ 86%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters4-1] PASSED [ 86%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters5-1] PASSED [ 87%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters6-1] PASSED [ 87%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters7-1] PASSED [ 87%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters8-1] PASSED [ 88%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters9-3] PASSED [ 88%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters10-4] PASSED [ 89%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters11-3] PASSED [ 89%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters12-2] PASSED [ 89%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters13-1] PASSED [ 90%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters14-1] PASSED [ 90%]
cli_anything/teams/tests/test_library.py::TestList::test_date_filter_excludes_and_counts_undated PASSED [ 91%]
cli_anything/teams/tests/test_library.py::TestList::test_broken_file_is_skipped PASSED [ 91%]
cli_anything/teams/tests/test_library.py::TestList::test_empty_library PASSED [ 91%]
cli_anything/teams/tests/test_library.py::TestList::test_resolve_id PASSED [ 92%]
cli_anything/teams/tests/test_library.py::TestSearch::test_accent_and_case_insensitive PASSED [ 92%]
cli_anything/teams/tests/test_library.py::TestSearch::test_hit_has_meeting_time_speaker PASSED [ 93%]
cli_anything/teams/tests/test_library.py::TestSearch::test_time_of_segment_inside_block PASSED [ 93%]
cli_anything/teams/tests/test_library.py::TestSearch::test_context PASSED [ 93%]
cli_anything/teams/tests/test_library.py::TestSearch::test_filters PASSED [ 94%]
cli_anything/teams/tests/test_library.py::TestSearch::test_regex PASSED  [ 94%]
cli_anything/teams/tests/test_library.py::TestSearch::test_limit PASSED  [ 95%]
cli_anything/teams/tests/test_library.py::TestSearch::test_no_hits_and_errors PASSED [ 95%]
cli_anything/teams/tests/test_library.py::TestSearch::test_v1_transcript_is_searched PASSED [ 95%]
cli_anything/teams/tests/test_library.py::TestUnicodeNames::test_strings_really_differ PASSED [ 96%]
cli_anything/teams/tests/test_library.py::TestUnicodeNames::test_id_and_fields_are_nfc[[O\u0301tica_SP] - Previsa\u0303o de Orc\u0327amentos - Reunia\u0303o de alinhamento.vtt] PASSED [ 96%]
cli_anything/teams/tests/test_library.py::TestUnicodeNames::test_id_and_fields_are_nfc[[\xd3tica_SP] - Previs\xe3o de Or\xe7amentos - Reuni\xe3o de alinhamento.vtt] PASSED [ 97%]
cli_anything/teams/tests/test_library.py::TestUnicodeNames::test_both_forms_give_same_id PASSED [ 97%]
cli_anything/teams/tests/test_library.py::TestUnicodeNames::test_resolve_id_accepts_both_forms PASSED [ 97%]
cli_anything/teams/tests/test_library.py::TestUnicodeNames::test_legacy_id_still_accessible PASSED [ 98%]
cli_anything/teams/tests/test_library.py::TestUnicodeNames::test_reimport_of_legacy_entry_is_not_duplicated PASSED [ 98%]
cli_anything/teams/tests/test_library.py::TestUnicodeNames::test_list_shows_nfc_for_legacy_entry PASSED [ 99%]
cli_anything/teams/tests/test_library.py::TestUnicodeNames::test_search_and_filters_unchanged PASSED [ 99%]
cli_anything/teams/tests/test_library.py::TestUnicodeNames::test_display_width PASSED [100%]

======================= 248 passed, 1 skipped in 35.28s ========================
```

### Resumo

- **248 aprovados, 0 falhos, 1 pulado** (249 coletados) em ~35 s.
  - `test_browser.py`: 38 (permissões, mascaramento, estado de login sem
    navegador, e 6 com o Chrome instalado sobre páginas sintéticas).
  - `test_full_e2e.py::TestStage2CLI`: 5 pelo comando instalado.
  - O pulado continua sendo o teste opcional com VTT real.
- Em todas as sondas sintéticas: `find_leaks` vazio para nomes, falas, título,
  ids, token e data inventados; relatório com 600 numa pasta 700; nenhum clique
  nos botões "perigosos" (contador do servidor = 0).

### Verificações manuais sem login (fora do repositório)

Rodadas com `CLI_ANYTHING_TEAMS_HOME` temporário; nenhum dado de reunião
envolvido.

| Verificação | Resultado |
|---|---|
| Instalação sem o extra (venv separado, só `pip install -e .`) | `meeting probe` sai com código 1 e a mensagem `pip install "cli-anything-teams[browser]"`; `auth status` e `transcript list` funcionam |
| `auth status --check` com perfil novo no Teams real | `signed_out`; antes do ajuste, a primeira leitura em `teams.microsoft.com/v2/` dava falso `signed_in` — agora são exigidas 3 leituras seguidas com conta MSAL |
| `auth login --timeout 25` sem digitar nada | janela visível do Chrome com o perfil dedicado abre e fecha; código 1 com "login não detectado" |
| `meeting probe` num link `teams.microsoft.com/l/meetingrecap?...` inventado | passa pela tela `/dl/launcher/` escolhendo "usar o aplicativo Web", termina em `login.microsoftonline.com`, `session: signed_out`; relatório 600 |
| Processos do Chrome com o perfil da CLI depois dos testes | nenhum |

### Lacunas de cobertura

- **Nada foi verificado com sessão ativa**: detecção de login depois do MFA,
  estrutura real da recapitulação, painel de transcrição, controle de download e
  a hipótese `media/transcripts/…/streamContent` dependem de o dono rodar
  `auth login` e `meeting probe` num link dele.
- O vocabulário de rótulos e de caminhos é fixo; rótulos desconhecidos viram `…`
  (perde informação, mas não vaza). Ajustar depois do primeiro relatório real.

## Parte 8 — Detecção de login, trava de ingresso e modo agenda

### Defeito

Com o login real do dono, `auth login` ficou em "pending" para sempre. Causa
(confirmada com a sessão real, só nomes e contagens): o Teams web roda em
`teams.cloud.microsoft` com MSAL v4, cujas chaves são
`msal.2|<homeId>|login.windows.net|idtoken|…` e `msal.2.account.keys` (valores
cifrados); o detector só conhecia `…-idtoken-…` e `msal.account.keys`. Além
disso, um `SingletonLock` órfão (Chrome encerrado à força) fazia a CLI dizer que
o perfil estava em uso.

### Plano (casos novos, todos sintéticos)

| Área | Casos |
|---|---|
| tipo de página | `teams.cloud.microsoft`, `teams.microsoft.com`, subdomínios, lançador nos dois hosts, login, outra página da Microsoft, outro domínio |
| sinais | cookies de sessão por **nome** (anônimo vs. com `authtoken`/`skypetoken_asm`; mesmo nome em outro host não conta; valores nunca aparecem); combinações de host, formulário, cookie, MSAL |
| leitura real no Chrome | só chaves MSAL v4 → sessão; só cookie → sessão; só interface → indeterminado com explicação; host não-Teams com chaves → indeterminado |
| diagnóstico | arquivo 600 em pasta 700; formas de chaves com `<guid>`, `<email>`, `https://<host>`; nenhum valor de armazenamento |
| login | linhas de progresso sem URL; dica após o tempo; Enter validado pela página (`owner_confirmed`); tempo esgotado com a última leitura explicada |
| lock do perfil | PID morto → livre; PID vivo que não é Chrome com o perfil → livre; lock de outra máquina → em uso; perfil aberto por outro processo → `status --check` e `probe` falham em < 5 s dizendo quem segura |
| trava de ingresso | lançador de `/meet/` cujo botão tem rótulo acessível "Ingressar…" não é atravessado; tela de pré-entrada: nenhum clique, câmera/microfone negados; vocabulário proibido (ingressar, join, gravação, aceitar, enviar, câmera) e permitido (recapitulação, transcrição, mês anterior, "Gravações e transcrições") |
| modo agenda | página sintética com app de calendário em iframe `/hosted/calendar/view/month`, "Ir para o mês anterior", evento com título e hora, cartão com "Ingressar", "Aceitar" e "Exibir recapitulação"; acha o evento um mês antes, abre a recapitulação, lê o painel, nenhum clique proibido, título ausente do relatório; título inexistente |

### Resultado

```bash
CLI_ANYTHING_FORCE_INSTALLED=1 python -m pytest cli_anything/teams/tests -v --tb=short
```

```
============================= test session starts ==============================
platform darwin -- Python 3.13.18, pytest-9.2.0, pluggy-1.7.0 -- .venv/bin/python

cli_anything/teams/tests/test_browser.py::TestPermissions::test_new_state_is_private PASSED [  0%]
cli_anything/teams/tests/test_browser.py::TestPermissions::test_existing_state_is_tightened PASSED [  0%]
cli_anything/teams/tests/test_browser.py::TestPermissions::test_chrome_profile_files_left_alone PASSED [  1%]
cli_anything/teams/tests/test_browser.py::TestPermissions::test_output_outside_state_not_forced PASSED [  1%]
cli_anything/teams/tests/test_browser.py::TestMasking::test_host[teams.microsoft.com-teams.microsoft.com] PASSED [  1%]
cli_anything/teams/tests/test_browser.py::TestMasking::test_host[login.microsoftonline.com-login.microsoftonline.com] PASSED [  2%]
cli_anything/teams/tests/test_browser.py::TestMasking::test_host[acmesynthetic-my.sharepoint.com-<tenant>-my.sharepoint.com] PASSED [  2%]
cli_anything/teams/tests/test_browser.py::TestMasking::test_host[acmesynthetic.sharepoint.com-<tenant>.sharepoint.com] PASSED [  2%]
cli_anything/teams/tests/test_browser.py::TestMasking::test_host[statics.teams.cdn.office.net-statics.teams.cdn.office.net] PASSED [  3%]
cli_anything/teams/tests/test_browser.py::TestMasking::test_host[example.org-<other-domain>] PASSED [  3%]
cli_anything/teams/tests/test_browser.py::TestMasking::test_host[127.0.0.1-<local>] PASSED [  3%]
cli_anything/teams/tests/test_browser.py::TestMasking::test_url_hypothesis_path PASSED [  4%]
cli_anything/teams/tests/test_browser.py::TestMasking::test_url_personal_site_and_numbers PASSED [  4%]
cli_anything/teams/tests/test_browser.py::TestMasking::test_url_unknown_segments PASSED [  4%]
cli_anything/teams/tests/test_browser.py::TestMasking::test_safe_label PASSED [  5%]
cli_anything/teams/tests/test_browser.py::TestMasking::test_safe_token[transcript-list-True] PASSED [  5%]
cli_anything/teams/tests/test_browser.py::TestMasking::test_safe_token[fui-Button-True] PASSED [  5%]
cli_anything/teams/tests/test_browser.py::TestMasking::test_safe_token[aria-setsize-True] PASSED [  6%]
cli_anything/teams/tests/test_browser.py::TestMasking::test_safe_token[item-3f2a9c1e-7b4d-False] PASSED [  6%]
cli_anything/teams/tests/test_browser.py::TestMasking::test_safe_token[19:abc@thread-False] PASSED [  6%]
cli_anything/teams/tests/test_browser.py::TestMasking::test_safe_token[xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx-False] PASSED [  7%]
cli_anything/teams/tests/test_browser.py::TestMasking::test_safe_token[user12345-False] PASSED [  7%]
cli_anything/teams/tests/test_browser.py::TestMasking::test_find_leaks PASSED [  7%]
cli_anything/teams/tests/test_browser.py::TestMasking::test_transcript_request_hint PASSED [  8%]
cli_anything/teams/tests/test_browser.py::TestAuthOffline::test_profile_path_is_inside_state PASSED [  8%]
cli_anything/teams/tests/test_browser.py::TestAuthOffline::test_status_no_profile PASSED [  8%]
cli_anything/teams/tests/test_browser.py::TestAuthOffline::test_status_profile_without_login PASSED [  9%]
cli_anything/teams/tests/test_browser.py::TestAuthOffline::test_classify PASSED [  9%]
cli_anything/teams/tests/test_browser.py::TestAuthOffline::test_logout_to_trash PASSED [  9%]
cli_anything/teams/tests/test_browser.py::TestAuthOffline::test_logout_delete_per_file PASSED [ 10%]
cli_anything/teams/tests/test_browser.py::TestAuthOffline::test_logout_refuses_open_profile PASSED [ 10%]
cli_anything/teams/tests/test_browser.py::TestAuthOffline::test_missing_extra_message PASSED [ 10%]
cli_anything/teams/tests/test_browser.py::TestWithChrome::test_profile_opens_private_and_closes PASSED [ 11%]
cli_anything/teams/tests/test_browser.py::TestWithChrome::test_status_check_signed_out_and_in PASSED [ 11%]
cli_anything/teams/tests/test_browser.py::TestWithChrome::test_probe_recap_page PASSED [ 12%]
cli_anything/teams/tests/test_browser.py::TestWithChrome::test_probe_empty_page_and_login_redirect PASSED [ 12%]
cli_anything/teams/tests/test_browser.py::TestWithChrome::test_probe_goes_through_launcher_page PASSED [ 12%]
cli_anything/teams/tests/test_browser.py::TestWithChrome::test_probe_rejects_plain_http_remote PASSED [ 13%]
cli_anything/teams/tests/test_browser.py::TestDetection::test_host_kind[teams.cloud.microsoft-/-teams] PASSED [ 13%]
cli_anything/teams/tests/test_browser.py::TestDetection::test_host_kind[teams.microsoft.com-/v2/-teams] PASSED [ 13%]
cli_anything/teams/tests/test_browser.py::TestDetection::test_host_kind[x.teams.cloud.microsoft-/-teams] PASSED [ 14%]
cli_anything/teams/tests/test_browser.py::TestDetection::test_host_kind[teams.microsoft.com-/dl/launcher/launcher.html-launcher] PASSED [ 14%]
cli_anything/teams/tests/test_browser.py::TestDetection::test_host_kind[teams.cloud.microsoft-/dl/launcher/launcher.html-launcher] PASSED [ 14%]
cli_anything/teams/tests/test_browser.py::TestDetection::test_host_kind[login.microsoftonline.com-/common/oauth2-login] PASSED [ 15%]
cli_anything/teams/tests/test_browser.py::TestDetection::test_host_kind[outlook.office.com-/mail-microsoft] PASSED [ 15%]
cli_anything/teams/tests/test_browser.py::TestDetection::test_host_kind[example.org-/-other] PASSED [ 15%]
cli_anything/teams/tests/test_browser.py::TestDetection::test_cookie_signals_names_only PASSED [ 16%]
cli_anything/teams/tests/test_browser.py::TestDetection::test_classify_combinations PASSED [ 16%]
cli_anything/teams/tests/test_browser.py::TestDetection::test_explain_has_no_url PASSED [ 16%]
cli_anything/teams/tests/test_browser.py::TestDetection::test_key_shape[name0-msal.2|<guid>.<guid>|login.windows.net|idtoken|x] PASSED [ 17%]
cli_anything/teams/tests/test_browser.py::TestDetection::test_key_shape[tmp.auth.v1.x.Token.https://acmesintetica-my.sharepoint.com/-tmp.auth.v1.x.Token.https://<host>/] PASSED [ 17%]
cli_anything/teams/tests/test_browser.py::TestDetection::test_key_shape[cache.fulana@acmesintetica.example-<email>] PASSED [ 17%]
cli_anything/teams/tests/test_browser.py::TestDetection::test_key_shape[19:fulana@acme.example-19:<email>] PASSED [ 18%]
cli_anything/teams/tests/test_browser.py::TestDetection::test_key_shape[user-1234567-user-<n>] PASSED [ 18%]
cli_anything/teams/tests/test_browser.py::TestDetection::test_confirm_reading PASSED [ 18%]
cli_anything/teams/tests/test_browser.py::TestProfileLock::test_stale_lock_dead_pid_is_free PASSED [ 19%]
cli_anything/teams/tests/test_browser.py::TestProfileLock::test_live_pid_that_is_not_chrome_is_free PASSED [ 19%]
cli_anything/teams/tests/test_browser.py::TestProfileLock::test_lock_from_other_host_counts PASSED [ 19%]
cli_anything/teams/tests/test_browser.py::TestProfileLock::test_describe_command PASSED [ 20%]
cli_anything/teams/tests/test_browser.py::TestDetectionWithChrome::test_msal_v4_keys_without_cookie PASSED [ 20%]
cli_anything/teams/tests/test_browser.py::TestDetectionWithChrome::test_session_cookie_without_msal PASSED [ 20%]
cli_anything/teams/tests/test_browser.py::TestDetectionWithChrome::test_app_shell_alone_is_not_enough PASSED [ 21%]
cli_anything/teams/tests/test_browser.py::TestDetectionWithChrome::test_login_reports_progress_and_accepts_confirmation PASSED [ 21%]
cli_anything/teams/tests/test_browser.py::TestDetectionWithChrome::test_login_times_out_with_explanation PASSED [ 21%]
cli_anything/teams/tests/test_browser.py::TestDetectionWithChrome::test_busy_profile_fails_fast PASSED [ 22%]
cli_anything/teams/tests/test_browser.py::TestJoinGuard::test_meet_launcher_is_not_crossed PASSED [ 22%]
cli_anything/teams/tests/test_browser.py::TestJoinGuard::test_prejoin_screen_no_interaction_no_media PASSED [ 23%]
cli_anything/teams/tests/test_browser.py::TestJoinGuard::test_forbidden_vocabulary[Ingressar agora-True] PASSED [ 23%]
cli_anything/teams/tests/test_browser.py::TestJoinGuard::test_forbidden_vocabulary[Join now-True] PASSED [ 23%]
cli_anything/teams/tests/test_browser.py::TestJoinGuard::test_forbidden_vocabulary[Continuar neste navegador | Ingressar na reuni\xe3o deste navegador-True] PASSED [ 24%]
cli_anything/teams/tests/test_browser.py::TestJoinGuard::test_forbidden_vocabulary[Iniciar grava\xe7\xe3o-True] PASSED [ 24%]
cli_anything/teams/tests/test_browser.py::TestJoinGuard::test_forbidden_vocabulary[Aceitar-True] PASSED [ 24%]
cli_anything/teams/tests/test_browser.py::TestJoinGuard::test_forbidden_vocabulary[Enviar-True] PASSED [ 25%]
cli_anything/teams/tests/test_browser.py::TestJoinGuard::test_forbidden_vocabulary[Ligar c\xe2mera-True] PASSED [ 25%]
cli_anything/teams/tests/test_browser.py::TestJoinGuard::test_forbidden_vocabulary[Exibir recapitula\xe7\xe3o-False] PASSED [ 25%]
cli_anything/teams/tests/test_browser.py::TestJoinGuard::test_forbidden_vocabulary[Transcri\xe7\xe3o-False] PASSED [ 26%]
cli_anything/teams/tests/test_browser.py::TestJoinGuard::test_forbidden_vocabulary[Ir para o m\xeas anterior-False] PASSED [ 26%]
cli_anything/teams/tests/test_browser.py::TestJoinGuard::test_forbidden_vocabulary[Grava\xe7\xf5es e transcri\xe7\xf5es-False] PASSED [ 26%]
cli_anything/teams/tests/test_browser.py::TestCalendarProbe::test_finds_event_and_opens_recap_without_writing_title PASSED [ 27%]
cli_anything/teams/tests/test_browser.py::TestCalendarProbe::test_title_not_found PASSED [ 27%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_vtt_full PASSED [ 27%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_vtt_without_hours PASSED [ 28%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_vtt_comma PASSED [ 28%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_vtt_invalid[] PASSED [ 28%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_vtt_invalid[abc] PASSED [ 29%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_vtt_invalid[00:61:00.000] PASSED [ 29%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_vtt_invalid[1:2] PASSED [ 29%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_vtt_invalid[00:00:00.0000] PASSED [ 30%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_clock_classic_short_fraction PASSED [ 30%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_clock_minutes_seconds PASSED [ 30%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_clock_invalid PASSED [ 31%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_format PASSED  [ 31%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_fixture_structure PASSED [ 31%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_fixture_is_crlf_without_bom PASSED [ 32%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_bom_and_lf PASSED [ 32%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_lone_cr PASSED [ 32%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_empty_file PASSED [ 33%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_whitespace_and_bom_only PASSED [ 33%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_header_only PASSED [ 34%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_missing_header_warns PASSED [ 34%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_not_vtt PASSED [ 34%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_note_and_style_blocks_skipped PASSED [ 35%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_cue_without_speaker PASSED [ 35%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_cue_settings_ignored PASSED [ 35%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_end_before_start_is_error PASSED [ 36%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_bad_timestamp_is_error PASSED [ 36%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_orphan_text_appended_with_warning PASSED [ 36%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_two_lines_before_timing_is_error PASSED [ 37%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_non_utf8_is_error PASSED [ 37%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_generic_id_has_no_utterance_key PASSED [ 37%]
cli_anything/teams/tests/test_core.py::TestPayload::test_multiline_voice PASSED [ 38%]
cli_anything/teams/tests/test_core.py::TestPayload::test_voice_with_class_and_entities PASSED [ 38%]
cli_anything/teams/tests/test_core.py::TestPayload::test_multiple_voices PASSED [ 38%]
cli_anything/teams/tests/test_core.py::TestPayload::test_voice_without_close PASSED [ 39%]
cli_anything/teams/tests/test_core.py::TestPayload::test_styling_tags_removed PASSED [ 39%]
cli_anything/teams/tests/test_core.py::TestPayload::test_empty_payload PASSED [ 39%]
cli_anything/teams/tests/test_core.py::TestPayload::test_special_characters_in_name PASSED [ 40%]
cli_anything/teams/tests/test_core.py::TestDocxParser::test_extract_paragraphs_br_and_tab PASSED [ 40%]
cli_anything/teams/tests/test_core.py::TestDocxParser::test_classic_fixture PASSED [ 40%]
cli_anything/teams/tests/test_core.py::TestDocxParser::test_modern_fixture PASSED [ 41%]
cli_anything/teams/tests/test_core.py::TestDocxParser::test_modern_backwards_time_is_text PASSED [ 41%]
cli_anything/teams/tests/test_core.py::TestDocxParser::test_classic_single_line_entry PASSED [ 41%]
cli_anything/teams/tests/test_core.py::TestDocxParser::test_not_a_zip PASSED [ 42%]
cli_anything/teams/tests/test_core.py::TestDocxParser::test_zip_without_document PASSED [ 42%]
cli_anything/teams/tests/test_core.py::TestDocxParser::test_empty_document PASSED [ 42%]
cli_anything/teams/tests/test_core.py::TestDocxParser::test_unrecognized_document PASSED [ 43%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_display_name PASSED [ 43%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_same_utterance_joined_despite_long_pause PASSED [ 43%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_pause_limit PASSED [ 44%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_negative_gap_rejected PASSED [ 44%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_speaker_change_splits PASSED [ 45%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_interjection_inside_utterance PASSED [ 45%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_unknown_speakers_grouped PASSED [ 45%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_sort_out_of_order PASSED [ 46%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_talk_time_no_double_count PASSED [ 46%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_language PASSED [ 46%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_normalize_fixture PASSED [ 47%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_normalize_max_gap_zero PASSED [ 47%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_normalize_reorders_with_warning PASSED [ 47%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_regroup PASSED [ 48%]
cli_anything/teams/tests/test_core.py::TestTranscript::test_import_save_load PASSED [ 48%]
cli_anything/teams/tests/test_core.py::TestTranscript::test_unsupported_extension PASSED [ 48%]
cli_anything/teams/tests/test_core.py::TestTranscript::test_missing_file PASSED [ 49%]
cli_anything/teams/tests/test_core.py::TestTranscript::test_empty_docx_file PASSED [ 49%]
cli_anything/teams/tests/test_core.py::TestTranscript::test_load_wrong_schema PASSED [ 49%]
cli_anything/teams/tests/test_core.py::TestTranscript::test_load_invalid_json PASSED [ 50%]
cli_anything/teams/tests/test_core.py::TestTranscript::test_load_any_regroups PASSED [ 50%]
cli_anything/teams/tests/test_core.py::TestTranscript::test_info_and_speakers PASSED [ 50%]
cli_anything/teams/tests/test_core.py::TestSession::test_state_dir_env PASSED [ 51%]
cli_anything/teams/tests/test_core.py::TestSession::test_current_roundtrip PASSED [ 51%]
cli_anything/teams/tests/test_core.py::TestSession::test_default_output_path PASSED [ 51%]
cli_anything/teams/tests/test_core.py::TestExport::test_markdown PASSED  [ 52%]
cli_anything/teams/tests/test_core.py::TestExport::test_markdown_without_timestamps PASSED [ 52%]
cli_anything/teams/tests/test_core.py::TestExport::test_full_names PASSED [ 52%]
cli_anything/teams/tests/test_core.py::TestExport::test_text PASSED      [ 53%]
cli_anything/teams/tests/test_core.py::TestExport::test_json PASSED      [ 53%]
cli_anything/teams/tests/test_core.py::TestExport::test_unknown_format PASSED [ 53%]
cli_anything/teams/tests/test_core.py::TestExport::test_unknown_speaker_label PASSED [ 54%]
cli_anything/teams/tests/test_core.py::TestExport::test_estimated_note_for_modern_docx PASSED [ 54%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_help PASSED [ 54%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_version PASSED [ 55%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_import_vtt_json PASSED [ 55%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_import_default_location_and_current PASSED [ 56%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_import_stdout PASSED [ 56%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_import_docx_classic PASSED [ 56%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_import_docx_modern PASSED [ 57%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_export_md_from_current PASSED [ 57%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_export_md_no_timestamps_to_file PASSED [ 57%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_export_txt PASSED [ 58%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_export_json PASSED [ 58%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_export_json_wrapper PASSED [ 58%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_export_regroup PASSED [ 59%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_export_full_names PASSED [ 59%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_global_transcript_option PASSED [ 59%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_speakers PASSED [ 60%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_info PASSED [ 60%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_error_empty_file PASSED [ 60%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_error_unsupported_extension PASSED [ 61%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_error_vtt_without_cues PASSED [ 61%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_error_no_current PASSED [ 61%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_repl_scripted PASSED [ 62%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_import_folder_and_reimport PASSED [ 62%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_import_several_files_with_one_bad PASSED [ 62%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_import_single_status_and_date PASSED [ 63%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_output_option_rejected_in_batch PASSED [ 63%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_list_json_and_filters PASSED [ 63%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_list_human_table PASSED [ 64%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_list_empty PASSED [ 64%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_export_by_id PASSED [ 64%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_search_json PASSED [ 65%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_search_human PASSED [ 65%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_v1_transcript_listed_and_searched PASSED [ 65%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_nfd_and_nfc_names_align_and_share_id PASSED [ 66%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_repl_list_and_search PASSED [ 66%]
cli_anything/teams/tests/test_full_e2e.py::TestStage2CLI::test_help PASSED [ 67%]
cli_anything/teams/tests/test_full_e2e.py::TestStage2CLI::test_status_and_logout_without_profile PASSED [ 67%]
cli_anything/teams/tests/test_full_e2e.py::TestStage2CLI::test_missing_extra PASSED [ 67%]
cli_anything/teams/tests/test_full_e2e.py::TestStage2CLI::test_state_permissions PASSED [ 68%]
cli_anything/teams/tests/test_full_e2e.py::TestStage2CLI::test_probe_synthetic_page PASSED [ 68%]
cli_anything/teams/tests/test_full_e2e.py::TestRealExport::test_real_vtt_aggregates SKIPPED [ 68%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_pattern[[Acme_RJ] - Portal do Aluno - Kickoff.vtt-expected0] PASSED [ 69%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_pattern[[ACME_RJ]- Portal do Aluno - Revis\xe3o.vtt-expected1] PASSED [ 69%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_pattern[[ Acme_RJ ]  -  Portal  do Aluno  -  Kickoff .vtt-expected2] PASSED [ 69%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_pattern[[acme_rj]-Portal do Aluno - Kickoff.docx-expected3] PASSED [ 70%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_pattern[[Lumen] - Metro-DF - Valida\xe7\xe3o.vtt-expected4] PASSED [ 70%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_pattern[[Lumen] - App - Sprint 3 - parte 2.vtt-expected5] PASSED [ 70%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_pattern[[Lumen] - App -Sprint 3.vtt-expected6] PASSED [ 71%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_not_pattern_leaves_fields_empty[reuniao_solta.vtt] PASSED [ 71%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_not_pattern_leaves_fields_empty[Acme - Portal - Kickoff.vtt] PASSED [ 71%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_not_pattern_leaves_fields_empty[[] - Portal - Kickoff.vtt] PASSED [ 72%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_not_pattern_leaves_fields_empty[[Acme] - Portal do Aluno.vtt] PASSED [ 72%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_not_pattern_leaves_fields_empty[[Acme] - Metro-DF.vtt] PASSED [ 72%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_not_pattern_leaves_fields_empty[[Acme] Portal - Kickoff.vtt] PASSED [ 73%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_not_pattern_leaves_fields_empty[] PASSED [ 73%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_client_key_unifies_case_and_separators PASSED [ 73%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_date_arg PASSED [ 74%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_date_text[3 de outubro de 2026, 14:00-expected0] PASSED [ 74%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_date_text[3 de mar\xe7o de 2026-expected1] PASSED [ 74%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_date_text[October 3, 2026, 2:00PM-expected2] PASSED [ 75%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_date_text[3 October 2026-expected3] PASSED [ 75%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_date_text[2026-10-03-expected4] PASSED [ 75%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_date_text[25/04/2026 10:00-expected5] PASSED [ 76%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_date_text[4/25/2026 10:00 AM-expected6] PASSED [ 76%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_date_text[03/04/2026-None] PASSED [ 76%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_date_text[31 de fevereiro de 2026-None] PASSED [ 77%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_date_text[sem data aqui-None] PASSED [ 77%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_date_text[None-None] PASSED [ 78%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_vtt_date_is_estimated_from_mtime PASSED [ 78%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_manual_date_wins PASSED [ 78%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_docx_header_date PASSED [ 79%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_unknown_date PASSED [ 79%]
cli_anything/teams/tests/test_library.py::TestSchemaV1::test_upgrade_with_source_present PASSED [ 79%]
cli_anything/teams/tests/test_library.py::TestSchemaV1::test_upgrade_without_source_has_no_date PASSED [ 80%]
cli_anything/teams/tests/test_library.py::TestSchemaV1::test_upgrade_with_changed_source_has_no_date PASSED [ 80%]
cli_anything/teams/tests/test_library.py::TestSchemaV1::test_unsupported_version PASSED [ 80%]
cli_anything/teams/tests/test_library.py::TestTextSearch::test_fold PASSED [ 81%]
cli_anything/teams/tests/test_library.py::TestTextSearch::test_literal_ignores_case_and_accents PASSED [ 81%]
cli_anything/teams/tests/test_library.py::TestTextSearch::test_literal_whitespace_and_special_chars PASSED [ 81%]
cli_anything/teams/tests/test_library.py::TestTextSearch::test_expanding_characters_keep_positions PASSED [ 82%]
cli_anything/teams/tests/test_library.py::TestTextSearch::test_regex PASSED [ 82%]
cli_anything/teams/tests/test_library.py::TestTextSearch::test_regex_empty_matches_ignored PASSED [ 82%]
cli_anything/teams/tests/test_library.py::TestTextSearch::test_errors PASSED [ 83%]
cli_anything/teams/tests/test_library.py::TestImport::test_import_then_kept PASSED [ 83%]
cli_anything/teams/tests/test_library.py::TestImport::test_changed_content_same_path_updates PASSED [ 83%]
cli_anything/teams/tests/test_library.py::TestImport::test_same_content_other_name_is_kept PASSED [ 84%]
cli_anything/teams/tests/test_library.py::TestImport::test_same_name_other_folder_other_content_is_new_entry PASSED [ 84%]
cli_anything/teams/tests/test_library.py::TestImport::test_date_change_updates_and_manual_date_is_preserved PASSED [ 84%]
cli_anything/teams/tests/test_library.py::TestImport::test_max_gap_kept_unless_given PASSED [ 85%]
cli_anything/teams/tests/test_library.py::TestImport::test_v1_entry_is_upgraded_on_reimport PASSED [ 85%]
cli_anything/teams/tests/test_library.py::TestImport::test_explicit_output_bypasses_library PASSED [ 85%]
cli_anything/teams/tests/test_library.py::TestImport::test_collect_sources PASSED [ 86%]
cli_anything/teams/tests/test_library.py::TestList::test_all_sorted_newest_first PASSED [ 86%]
cli_anything/teams/tests/test_library.py::TestList::test_undated_last PASSED [ 86%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters0-2] PASSED [ 87%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters1-2] PASSED [ 87%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters2-1] PASSED [ 87%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters3-2] PASSED [ 88%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters4-1] PASSED [ 88%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters5-1] PASSED [ 89%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters6-1] PASSED [ 89%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters7-1] PASSED [ 89%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters8-1] PASSED [ 90%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters9-3] PASSED [ 90%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters10-4] PASSED [ 90%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters11-3] PASSED [ 91%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters12-2] PASSED [ 91%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters13-1] PASSED [ 91%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters14-1] PASSED [ 92%]
cli_anything/teams/tests/test_library.py::TestList::test_date_filter_excludes_and_counts_undated PASSED [ 92%]
cli_anything/teams/tests/test_library.py::TestList::test_broken_file_is_skipped PASSED [ 92%]
cli_anything/teams/tests/test_library.py::TestList::test_empty_library PASSED [ 93%]
cli_anything/teams/tests/test_library.py::TestList::test_resolve_id PASSED [ 93%]
cli_anything/teams/tests/test_library.py::TestSearch::test_accent_and_case_insensitive PASSED [ 93%]
cli_anything/teams/tests/test_library.py::TestSearch::test_hit_has_meeting_time_speaker PASSED [ 94%]
cli_anything/teams/tests/test_library.py::TestSearch::test_time_of_segment_inside_block PASSED [ 94%]
cli_anything/teams/tests/test_library.py::TestSearch::test_context PASSED [ 94%]
cli_anything/teams/tests/test_library.py::TestSearch::test_filters PASSED [ 95%]
cli_anything/teams/tests/test_library.py::TestSearch::test_regex PASSED  [ 95%]
cli_anything/teams/tests/test_library.py::TestSearch::test_limit PASSED  [ 95%]
cli_anything/teams/tests/test_library.py::TestSearch::test_no_hits_and_errors PASSED [ 96%]
cli_anything/teams/tests/test_library.py::TestSearch::test_v1_transcript_is_searched PASSED [ 96%]
cli_anything/teams/tests/test_library.py::TestUnicodeNames::test_strings_really_differ PASSED [ 96%]
cli_anything/teams/tests/test_library.py::TestUnicodeNames::test_id_and_fields_are_nfc[[O\u0301tica_SP] - Previsa\u0303o de Orc\u0327amentos - Reunia\u0303o de alinhamento.vtt] PASSED [ 97%]
cli_anything/teams/tests/test_library.py::TestUnicodeNames::test_id_and_fields_are_nfc[[\xd3tica_SP] - Previs\xe3o de Or\xe7amentos - Reuni\xe3o de alinhamento.vtt] PASSED [ 97%]
cli_anything/teams/tests/test_library.py::TestUnicodeNames::test_both_forms_give_same_id PASSED [ 97%]
cli_anything/teams/tests/test_library.py::TestUnicodeNames::test_resolve_id_accepts_both_forms PASSED [ 98%]
cli_anything/teams/tests/test_library.py::TestUnicodeNames::test_legacy_id_still_accessible PASSED [ 98%]
cli_anything/teams/tests/test_library.py::TestUnicodeNames::test_reimport_of_legacy_entry_is_not_duplicated PASSED [ 98%]
cli_anything/teams/tests/test_library.py::TestUnicodeNames::test_list_shows_nfc_for_legacy_entry PASSED [ 99%]
cli_anything/teams/tests/test_library.py::TestUnicodeNames::test_search_and_filters_unchanged PASSED [ 99%]
cli_anything/teams/tests/test_library.py::TestUnicodeNames::test_display_width PASSED [100%]

================== 290 passed, 1 skipped in 90.62s (0:01:30) ===================
```

- **290 aprovados, 0 falhos, 1 pulado** (291 coletados) em ~91 s. O pulado é o
  teste opcional com VTT real.

### Validação com a sessão real do dono (fora do repositório; só formas e contagens)

| Verificação | Resultado |
|---|---|
| Lock deixado pelo `auth login` encerrado com Ctrl+C | PID morto → perfil tratado como livre |
| Ctrl+C no `auth login` (simulado num perfil temporário) | Chrome fecha, lock removido, mensagem "login interrompido" |
| `auth status --check --debug` | `signed_in`; página `teams.cloud.microsoft`; cookie de sessão sim; interface sim; MSAL: 1 conta, 1 id token (depois da correção); 5 leituras; diagnóstico 600 sem `@`, sem nome de pessoa nem do locatário |
| `meeting probe` com o link de entrada `/meet/…` | para no lançador: o botão "Continuar neste navegador" tem rótulo acessível "Ingressar na reunião deste navegador"; trava bloqueou; nenhum caminho de leitura sem ingressar |
| `meeting probe --calendar` com o título da reunião mais recente da biblioteca | agenda em visão mensal; achado 1 mês para trás (2 ocorrências); rótulo do evento com hora e dia, sem organizador; cartão com "Exibir recapitulação" (e um botão proibido, não clicado); player do Stream com abas Anotações/Transcrição; painel virtualizado com 33 de 500 falas no DOM; título ausente do relatório |
| Requisição da transcrição | `GET …/_api_cached/v2.1/drives/<id>/items/<id>/cdnmedia/transcripts?…&kid=…`, ~246 KB, bytes opacos (não UTF-8, gzip, zlib nem brotli) |
| Alcance da agenda | eventos em cada um dos 11 meses anteriores |

### Lacunas

- Leitura completa da transcrição (rolar a lista virtualizada) ainda não feita;
  é o próximo passo do `meeting fetch`.
- Uma reunião e um locatário; reuniões sem gravação, recorrentes ou de outro
  organizador não foram vistas.

---

## Parte 9 — `meeting list` e `meeting fetch` (leitura da tela)

### Plano

Fluxo: agenda do Teams web → cartão do evento → "Exibir recapitulação" → aba
Transcrição → lista virtualizada lida rolando até o fim. Testes sem sessão real,
sobre um Teams **sintético** local (`tests/fixtures/synthetic_teams.py`) que
reproduz o que a leitura real mostrou: agenda mensal num iframe, rótulos de
evento com e sem prefixo de ícone, eventos no mesmo horário, cartão que se
completa depois de abrir, organizador "você"/outra pessoa/desconhecido, painel
virtualizado com janelas sobrepostas, horário falado no `aria-label` da fala
(sem os segundos quando são zero), cabeçalho visual fora da fala, cópias de busca
ocultas com o mesmo id e um frame oculto pré-carregado com as primeiras linhas.

| Área | Casos |
|---|---|
| rótulos da agenda | `HH:MM para HH:MM`, `a`, inglês com AM/PM, título com vírgulas, prefixo "Ícone de …", dia inteiro e data inválida ignorados |
| horário da fala | `m:ss`, `h:mm:ss`, "0 minutos 6 segundos", "9 minutos", "1 hora 5 minutos", nome com sufixo numérico |
| seleção | parte do título sem caixa/acento, dia e intervalo, `--time` mais próximo em até 30 min, ambíguo → candidatos |
| completude | completa; posição faltando; total declarado maior; parou de carregar; fim não alcançado; horários fora de ordem |
| documento | `browser-session`/`teams-web`, data `calendar` não estimada, catálogo, chave de fala `<guid>/<n>`, fim estimado com aviso, organizador de terceiros e desconhecido, marca de parcial |
| biblioteca | mesma leitura → `kept`; leitura diferente da mesma reunião → `updated` no mesmo arquivo |
| fluxo no Chrome | leitura completa (120 falas) sem cliques proibidos; ambíguo e desempate por hora; não encontrado (4); sem recapitulação (6); painel travado (8) e `--allow-partial`; total divergente (8); sem aba de transcrição (7); intervalo atravessando meses; `meeting list` com recapitulação e organizador; sessão expirada (3); perfil em uso (10) |
| CLI | ajuda de `meeting list/fetch`, erros de argumento, extra ausente (código 2) |

### Validação com a sessão real do dono (biblioteca temporária; só números)

`CLI_ANYTHING_TEAMS_HOME` numa pasta temporária e
`CLI_ANYTHING_TEAMS_CHROME_PROFILE` apontando para o perfil com a sessão; a
biblioteca real do dono não foi tocada. Reunião escolhida: uma das 7 importadas
de `.vtt` (título só em memória).

| Medida | `.vtt` oficial | leitura da tela |
|---|---|---|
| falas (chaves `<guid>/<n>`) | 498 | 498 (as 498 em comum) |
| trechos | 843 | 498 (o painel junta os pedaços de cada fala) |
| falantes | 3 | 3 (mesmo conjunto; mesmo falante nas 498 falas) |
| palavras | 6.736 | 6.736 |
| texto por fala | — | 498 de 498 idênticos (razão média 1,000) |
| sequência de palavras | — | razão 0,985 (ordem de falas sobrepostas) |
| início das falas | — | diferença máx. 1,0 s, média 0,52 s (painel em segundos) |
| duração | 3.162 s | 3.223 s (fim da última fala estimado) |

Outras medidas reais:

- Leitura completa e comprovada em todas as execuções após as correções: 500/500
  entradas (a reunião acima) e 623/623 (outra reunião, 6 falantes, 5.043 s),
  9 a 11 passos de rolagem, 9 a 11 s de rolagem, ~50 s por `fetch` no total
  (dos quais 12 s de espera fixa antes da agenda).
- Buscar de novo a mesma reunião: `kept`, sem duplicar.
- `meeting list` de 5 dias com verificação de recapitulação: 4 eventos, 3 com
  recapitulação, 62 s.
- Busca só pelo assunto num dia com duas reuniões no mesmo horário: código 5
  com os dois candidatos (não escolhe).

Defeitos achados na leitura real e corrigidos (cada um tem teste sintético):
eventos que nunca apareciam na grade quando a agenda era aberta logo após o
Teams carregar; prefixo "Ícone de reunião, " no rótulo; botão de recapitulação
que só aparece segundos depois de o cartão abrir; clique em evento vizinho no
mesmo horário; cópias de busca ocultas com o mesmo id; horário da fala no
`aria-label` (sem segundos quando são zero); frame oculto com as 10 primeiras
linhas; área de rolagem que é o próprio documento do frame.

### Resultado

```bash
CLI_ANYTHING_FORCE_INSTALLED=1 python -m pytest cli_anything/teams/tests -v --tb=short
```

```
============================= test session starts ==============================
platform darwin -- Python 3.13.18, pytest-9.2.0, pluggy-1.7.0 -- .venv/bin/python

cli_anything/teams/tests/test_browser.py::TestPermissions::test_new_state_is_private PASSED [  0%]
cli_anything/teams/tests/test_browser.py::TestPermissions::test_existing_state_is_tightened PASSED [  0%]
cli_anything/teams/tests/test_browser.py::TestPermissions::test_chrome_profile_files_left_alone PASSED [  0%]
cli_anything/teams/tests/test_browser.py::TestPermissions::test_output_outside_state_not_forced PASSED [  1%]
cli_anything/teams/tests/test_browser.py::TestMasking::test_host[teams.microsoft.com-teams.microsoft.com] PASSED [  1%]
cli_anything/teams/tests/test_browser.py::TestMasking::test_host[login.microsoftonline.com-login.microsoftonline.com] PASSED [  1%]
cli_anything/teams/tests/test_browser.py::TestMasking::test_host[acmesynthetic-my.sharepoint.com-<tenant>-my.sharepoint.com] PASSED [  2%]
cli_anything/teams/tests/test_browser.py::TestMasking::test_host[acmesynthetic.sharepoint.com-<tenant>.sharepoint.com] PASSED [  2%]
cli_anything/teams/tests/test_browser.py::TestMasking::test_host[statics.teams.cdn.office.net-statics.teams.cdn.office.net] PASSED [  2%]
cli_anything/teams/tests/test_browser.py::TestMasking::test_host[example.org-<other-domain>] PASSED [  3%]
cli_anything/teams/tests/test_browser.py::TestMasking::test_host[127.0.0.1-<local>] PASSED [  3%]
cli_anything/teams/tests/test_browser.py::TestMasking::test_url_hypothesis_path PASSED [  3%]
cli_anything/teams/tests/test_browser.py::TestMasking::test_url_personal_site_and_numbers PASSED [  4%]
cli_anything/teams/tests/test_browser.py::TestMasking::test_url_unknown_segments PASSED [  4%]
cli_anything/teams/tests/test_browser.py::TestMasking::test_safe_label PASSED [  4%]
cli_anything/teams/tests/test_browser.py::TestMasking::test_safe_token[transcript-list-True] PASSED [  4%]
cli_anything/teams/tests/test_browser.py::TestMasking::test_safe_token[fui-Button-True] PASSED [  5%]
cli_anything/teams/tests/test_browser.py::TestMasking::test_safe_token[aria-setsize-True] PASSED [  5%]
cli_anything/teams/tests/test_browser.py::TestMasking::test_safe_token[item-3f2a9c1e-7b4d-False] PASSED [  5%]
cli_anything/teams/tests/test_browser.py::TestMasking::test_safe_token[19:abc@thread-False] PASSED [  6%]
cli_anything/teams/tests/test_browser.py::TestMasking::test_safe_token[xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx-False] PASSED [  6%]
cli_anything/teams/tests/test_browser.py::TestMasking::test_safe_token[user12345-False] PASSED [  6%]
cli_anything/teams/tests/test_browser.py::TestMasking::test_find_leaks PASSED [  7%]
cli_anything/teams/tests/test_browser.py::TestMasking::test_transcript_request_hint PASSED [  7%]
cli_anything/teams/tests/test_browser.py::TestAuthOffline::test_profile_path_is_inside_state PASSED [  7%]
cli_anything/teams/tests/test_browser.py::TestAuthOffline::test_status_no_profile PASSED [  8%]
cli_anything/teams/tests/test_browser.py::TestAuthOffline::test_status_profile_without_login PASSED [  8%]
cli_anything/teams/tests/test_browser.py::TestAuthOffline::test_classify PASSED [  8%]
cli_anything/teams/tests/test_browser.py::TestAuthOffline::test_logout_to_trash PASSED [  9%]
cli_anything/teams/tests/test_browser.py::TestAuthOffline::test_logout_delete_per_file PASSED [  9%]
cli_anything/teams/tests/test_browser.py::TestAuthOffline::test_logout_refuses_open_profile PASSED [  9%]
cli_anything/teams/tests/test_browser.py::TestAuthOffline::test_missing_extra_message PASSED [  9%]
cli_anything/teams/tests/test_browser.py::TestWithChrome::test_profile_opens_private_and_closes PASSED [ 10%]
cli_anything/teams/tests/test_browser.py::TestWithChrome::test_status_check_signed_out_and_in PASSED [ 10%]
cli_anything/teams/tests/test_browser.py::TestWithChrome::test_probe_recap_page PASSED [ 10%]
cli_anything/teams/tests/test_browser.py::TestWithChrome::test_probe_empty_page_and_login_redirect PASSED [ 11%]
cli_anything/teams/tests/test_browser.py::TestWithChrome::test_probe_goes_through_launcher_page PASSED [ 11%]
cli_anything/teams/tests/test_browser.py::TestWithChrome::test_probe_rejects_plain_http_remote PASSED [ 11%]
cli_anything/teams/tests/test_browser.py::TestDetection::test_host_kind[teams.cloud.microsoft-/-teams] PASSED [ 12%]
cli_anything/teams/tests/test_browser.py::TestDetection::test_host_kind[teams.microsoft.com-/v2/-teams] PASSED [ 12%]
cli_anything/teams/tests/test_browser.py::TestDetection::test_host_kind[x.teams.cloud.microsoft-/-teams] PASSED [ 12%]
cli_anything/teams/tests/test_browser.py::TestDetection::test_host_kind[teams.microsoft.com-/dl/launcher/launcher.html-launcher] PASSED [ 13%]
cli_anything/teams/tests/test_browser.py::TestDetection::test_host_kind[teams.cloud.microsoft-/dl/launcher/launcher.html-launcher] PASSED [ 13%]
cli_anything/teams/tests/test_browser.py::TestDetection::test_host_kind[login.microsoftonline.com-/common/oauth2-login] PASSED [ 13%]
cli_anything/teams/tests/test_browser.py::TestDetection::test_host_kind[outlook.office.com-/mail-microsoft] PASSED [ 13%]
cli_anything/teams/tests/test_browser.py::TestDetection::test_host_kind[example.org-/-other] PASSED [ 14%]
cli_anything/teams/tests/test_browser.py::TestDetection::test_cookie_signals_names_only PASSED [ 14%]
cli_anything/teams/tests/test_browser.py::TestDetection::test_classify_combinations PASSED [ 14%]
cli_anything/teams/tests/test_browser.py::TestDetection::test_explain_has_no_url PASSED [ 15%]
cli_anything/teams/tests/test_browser.py::TestDetection::test_key_shape[name0-msal.2|<guid>.<guid>|login.windows.net|idtoken|x] PASSED [ 15%]
cli_anything/teams/tests/test_browser.py::TestDetection::test_key_shape[tmp.auth.v1.x.Token.https://acmesintetica-my.sharepoint.com/-tmp.auth.v1.x.Token.https://<host>/] PASSED [ 15%]
cli_anything/teams/tests/test_browser.py::TestDetection::test_key_shape[cache.fulana@acmesintetica.example-<email>] PASSED [ 16%]
cli_anything/teams/tests/test_browser.py::TestDetection::test_key_shape[19:fulana@acme.example-19:<email>] PASSED [ 16%]
cli_anything/teams/tests/test_browser.py::TestDetection::test_key_shape[user-1234567-user-<n>] PASSED [ 16%]
cli_anything/teams/tests/test_browser.py::TestDetection::test_confirm_reading PASSED [ 17%]
cli_anything/teams/tests/test_browser.py::TestProfileLock::test_stale_lock_dead_pid_is_free PASSED [ 17%]
cli_anything/teams/tests/test_browser.py::TestProfileLock::test_live_pid_that_is_not_chrome_is_free PASSED [ 17%]
cli_anything/teams/tests/test_browser.py::TestProfileLock::test_lock_from_other_host_counts PASSED [ 18%]
cli_anything/teams/tests/test_browser.py::TestProfileLock::test_describe_command PASSED [ 18%]
cli_anything/teams/tests/test_browser.py::TestDetectionWithChrome::test_msal_v4_keys_without_cookie PASSED [ 18%]
cli_anything/teams/tests/test_browser.py::TestDetectionWithChrome::test_session_cookie_without_msal PASSED [ 18%]
cli_anything/teams/tests/test_browser.py::TestDetectionWithChrome::test_app_shell_alone_is_not_enough PASSED [ 19%]
cli_anything/teams/tests/test_browser.py::TestDetectionWithChrome::test_login_reports_progress_and_accepts_confirmation PASSED [ 19%]
cli_anything/teams/tests/test_browser.py::TestDetectionWithChrome::test_login_times_out_with_explanation PASSED [ 19%]
cli_anything/teams/tests/test_browser.py::TestDetectionWithChrome::test_busy_profile_fails_fast PASSED [ 20%]
cli_anything/teams/tests/test_browser.py::TestJoinGuard::test_meet_launcher_is_not_crossed PASSED [ 20%]
cli_anything/teams/tests/test_browser.py::TestJoinGuard::test_prejoin_screen_no_interaction_no_media PASSED [ 20%]
cli_anything/teams/tests/test_browser.py::TestJoinGuard::test_forbidden_vocabulary[Ingressar agora-True] PASSED [ 21%]
cli_anything/teams/tests/test_browser.py::TestJoinGuard::test_forbidden_vocabulary[Join now-True] PASSED [ 21%]
cli_anything/teams/tests/test_browser.py::TestJoinGuard::test_forbidden_vocabulary[Continuar neste navegador | Ingressar na reuni\xe3o deste navegador-True] PASSED [ 21%]
cli_anything/teams/tests/test_browser.py::TestJoinGuard::test_forbidden_vocabulary[Iniciar grava\xe7\xe3o-True] PASSED [ 22%]
cli_anything/teams/tests/test_browser.py::TestJoinGuard::test_forbidden_vocabulary[Aceitar-True] PASSED [ 22%]
cli_anything/teams/tests/test_browser.py::TestJoinGuard::test_forbidden_vocabulary[Enviar-True] PASSED [ 22%]
cli_anything/teams/tests/test_browser.py::TestJoinGuard::test_forbidden_vocabulary[Ligar c\xe2mera-True] PASSED [ 22%]
cli_anything/teams/tests/test_browser.py::TestJoinGuard::test_forbidden_vocabulary[Exibir recapitula\xe7\xe3o-False] PASSED [ 23%]
cli_anything/teams/tests/test_browser.py::TestJoinGuard::test_forbidden_vocabulary[Transcri\xe7\xe3o-False] PASSED [ 23%]
cli_anything/teams/tests/test_browser.py::TestJoinGuard::test_forbidden_vocabulary[Ir para o m\xeas anterior-False] PASSED [ 23%]
cli_anything/teams/tests/test_browser.py::TestJoinGuard::test_forbidden_vocabulary[Grava\xe7\xf5es e transcri\xe7\xf5es-False] PASSED [ 24%]
cli_anything/teams/tests/test_browser.py::TestCalendarProbe::test_finds_event_and_opens_recap_without_writing_title PASSED [ 24%]
cli_anything/teams/tests/test_browser.py::TestCalendarProbe::test_title_not_found PASSED [ 24%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_vtt_full PASSED [ 25%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_vtt_without_hours PASSED [ 25%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_vtt_comma PASSED [ 25%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_vtt_invalid[] PASSED [ 26%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_vtt_invalid[abc] PASSED [ 26%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_vtt_invalid[00:61:00.000] PASSED [ 26%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_vtt_invalid[1:2] PASSED [ 27%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_vtt_invalid[00:00:00.0000] PASSED [ 27%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_clock_classic_short_fraction PASSED [ 27%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_clock_minutes_seconds PASSED [ 27%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_clock_invalid PASSED [ 28%]
cli_anything/teams/tests/test_core.py::TestTimecode::test_format PASSED  [ 28%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_fixture_structure PASSED [ 28%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_fixture_is_crlf_without_bom PASSED [ 29%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_bom_and_lf PASSED [ 29%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_lone_cr PASSED [ 29%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_empty_file PASSED [ 30%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_whitespace_and_bom_only PASSED [ 30%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_header_only PASSED [ 30%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_missing_header_warns PASSED [ 31%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_not_vtt PASSED [ 31%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_note_and_style_blocks_skipped PASSED [ 31%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_cue_without_speaker PASSED [ 31%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_cue_settings_ignored PASSED [ 32%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_end_before_start_is_error PASSED [ 32%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_bad_timestamp_is_error PASSED [ 32%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_orphan_text_appended_with_warning PASSED [ 33%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_two_lines_before_timing_is_error PASSED [ 33%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_non_utf8_is_error PASSED [ 33%]
cli_anything/teams/tests/test_core.py::TestVttParser::test_generic_id_has_no_utterance_key PASSED [ 34%]
cli_anything/teams/tests/test_core.py::TestPayload::test_multiline_voice PASSED [ 34%]
cli_anything/teams/tests/test_core.py::TestPayload::test_voice_with_class_and_entities PASSED [ 34%]
cli_anything/teams/tests/test_core.py::TestPayload::test_multiple_voices PASSED [ 35%]
cli_anything/teams/tests/test_core.py::TestPayload::test_voice_without_close PASSED [ 35%]
cli_anything/teams/tests/test_core.py::TestPayload::test_styling_tags_removed PASSED [ 35%]
cli_anything/teams/tests/test_core.py::TestPayload::test_empty_payload PASSED [ 36%]
cli_anything/teams/tests/test_core.py::TestPayload::test_special_characters_in_name PASSED [ 36%]
cli_anything/teams/tests/test_core.py::TestDocxParser::test_extract_paragraphs_br_and_tab PASSED [ 36%]
cli_anything/teams/tests/test_core.py::TestDocxParser::test_classic_fixture PASSED [ 36%]
cli_anything/teams/tests/test_core.py::TestDocxParser::test_modern_fixture PASSED [ 37%]
cli_anything/teams/tests/test_core.py::TestDocxParser::test_modern_backwards_time_is_text PASSED [ 37%]
cli_anything/teams/tests/test_core.py::TestDocxParser::test_classic_single_line_entry PASSED [ 37%]
cli_anything/teams/tests/test_core.py::TestDocxParser::test_not_a_zip PASSED [ 38%]
cli_anything/teams/tests/test_core.py::TestDocxParser::test_zip_without_document PASSED [ 38%]
cli_anything/teams/tests/test_core.py::TestDocxParser::test_empty_document PASSED [ 38%]
cli_anything/teams/tests/test_core.py::TestDocxParser::test_unrecognized_document PASSED [ 39%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_display_name PASSED [ 39%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_same_utterance_joined_despite_long_pause PASSED [ 39%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_pause_limit PASSED [ 40%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_negative_gap_rejected PASSED [ 40%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_speaker_change_splits PASSED [ 40%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_interjection_inside_utterance PASSED [ 40%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_unknown_speakers_grouped PASSED [ 41%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_sort_out_of_order PASSED [ 41%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_talk_time_no_double_count PASSED [ 41%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_language PASSED [ 42%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_normalize_fixture PASSED [ 42%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_normalize_max_gap_zero PASSED [ 42%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_normalize_reorders_with_warning PASSED [ 43%]
cli_anything/teams/tests/test_core.py::TestNormalizer::test_regroup PASSED [ 43%]
cli_anything/teams/tests/test_core.py::TestTranscript::test_import_save_load PASSED [ 43%]
cli_anything/teams/tests/test_core.py::TestTranscript::test_unsupported_extension PASSED [ 44%]
cli_anything/teams/tests/test_core.py::TestTranscript::test_missing_file PASSED [ 44%]
cli_anything/teams/tests/test_core.py::TestTranscript::test_empty_docx_file PASSED [ 44%]
cli_anything/teams/tests/test_core.py::TestTranscript::test_load_wrong_schema PASSED [ 45%]
cli_anything/teams/tests/test_core.py::TestTranscript::test_load_invalid_json PASSED [ 45%]
cli_anything/teams/tests/test_core.py::TestTranscript::test_load_any_regroups PASSED [ 45%]
cli_anything/teams/tests/test_core.py::TestTranscript::test_info_and_speakers PASSED [ 45%]
cli_anything/teams/tests/test_core.py::TestSession::test_state_dir_env PASSED [ 46%]
cli_anything/teams/tests/test_core.py::TestSession::test_current_roundtrip PASSED [ 46%]
cli_anything/teams/tests/test_core.py::TestSession::test_default_output_path PASSED [ 46%]
cli_anything/teams/tests/test_core.py::TestExport::test_markdown PASSED  [ 47%]
cli_anything/teams/tests/test_core.py::TestExport::test_markdown_without_timestamps PASSED [ 47%]
cli_anything/teams/tests/test_core.py::TestExport::test_full_names PASSED [ 47%]
cli_anything/teams/tests/test_core.py::TestExport::test_text PASSED      [ 48%]
cli_anything/teams/tests/test_core.py::TestExport::test_json PASSED      [ 48%]
cli_anything/teams/tests/test_core.py::TestExport::test_unknown_format PASSED [ 48%]
cli_anything/teams/tests/test_core.py::TestExport::test_unknown_speaker_label PASSED [ 49%]
cli_anything/teams/tests/test_core.py::TestExport::test_estimated_note_for_modern_docx PASSED [ 49%]
cli_anything/teams/tests/test_fetch.py::TestParsing::test_event_label_pt PASSED [ 49%]
cli_anything/teams/tests/test_fetch.py::TestParsing::test_icon_prefix_is_dropped PASSED [ 50%]
cli_anything/teams/tests/test_fetch.py::TestParsing::test_event_label_en_and_invalid PASSED [ 50%]
cli_anything/teams/tests/test_fetch.py::TestParsing::test_clock[0:37-37] PASSED [ 50%]
cli_anything/teams/tests/test_fetch.py::TestParsing::test_clock[3:25-205] PASSED [ 50%]
cli_anything/teams/tests/test_fetch.py::TestParsing::test_clock[52:42-3162] PASSED [ 51%]
cli_anything/teams/tests/test_fetch.py::TestParsing::test_clock[1:02:03-3723] PASSED [ 51%]
cli_anything/teams/tests/test_fetch.py::TestParsing::test_clock[-None] PASSED [ 51%]
cli_anything/teams/tests/test_fetch.py::TestParsing::test_clock[ab-None] PASSED [ 52%]
cli_anything/teams/tests/test_fetch.py::TestParsing::test_select_events PASSED [ 52%]
cli_anything/teams/tests/test_fetch.py::TestParsing::test_organizer PASSED [ 52%]
cli_anything/teams/tests/test_fetch.py::TestCompleteness::test_complete PASSED [ 53%]
cli_anything/teams/tests/test_fetch.py::TestCompleteness::test_missing_position PASSED [ 53%]
cli_anything/teams/tests/test_fetch.py::TestCompleteness::test_declared_total_differs PASSED [ 53%]
cli_anything/teams/tests/test_fetch.py::TestCompleteness::test_stalled_or_not_at_bottom PASSED [ 54%]
cli_anything/teams/tests/test_fetch.py::TestCompleteness::test_times_must_be_monotonic PASSED [ 54%]
cli_anything/teams/tests/test_fetch.py::TestCompleteness::test_document_shape PASSED [ 54%]
cli_anything/teams/tests/test_fetch.py::TestCompleteness::test_third_party_and_unknown_organizer_warnings PASSED [ 54%]
cli_anything/teams/tests/test_fetch.py::TestCompleteness::test_partial_flag PASSED [ 55%]
cli_anything/teams/tests/test_fetch.py::TestCompleteness::test_store_document_does_not_duplicate PASSED [ 55%]
cli_anything/teams/tests/test_fetch.py::TestFetchFlow::test_fetch_complete_and_store PASSED [ 55%]
cli_anything/teams/tests/test_fetch.py::TestFetchFlow::test_ambiguous_then_time PASSED [ 56%]
cli_anything/teams/tests/test_fetch.py::TestFetchFlow::test_not_found_and_no_recap PASSED [ 56%]
cli_anything/teams/tests/test_fetch.py::TestFetchFlow::test_stalled_panel_is_not_saved_unless_partial PASSED [ 56%]
cli_anything/teams/tests/test_fetch.py::TestFetchFlow::test_declared_total_mismatch PASSED [ 57%]
cli_anything/teams/tests/test_fetch.py::TestFetchFlow::test_recap_without_transcript_tab PASSED [ 57%]
cli_anything/teams/tests/test_fetch.py::TestFetchFlow::test_range_across_months PASSED [ 57%]
cli_anything/teams/tests/test_fetch.py::TestFetchFlow::test_list_meetings PASSED [ 58%]
cli_anything/teams/tests/test_fetch.py::TestFetchFlow::test_session_expired PASSED [ 58%]
cli_anything/teams/tests/test_fetch.py::TestFetchFlow::test_busy_profile PASSED [ 58%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_help PASSED [ 59%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_version PASSED [ 59%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_import_vtt_json PASSED [ 59%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_import_default_location_and_current PASSED [ 59%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_import_stdout PASSED [ 60%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_import_docx_classic PASSED [ 60%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_import_docx_modern PASSED [ 60%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_export_md_from_current PASSED [ 61%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_export_md_no_timestamps_to_file PASSED [ 61%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_export_txt PASSED [ 61%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_export_json PASSED [ 62%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_export_json_wrapper PASSED [ 62%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_export_regroup PASSED [ 62%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_export_full_names PASSED [ 63%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_global_transcript_option PASSED [ 63%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_speakers PASSED [ 63%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_info PASSED [ 63%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_error_empty_file PASSED [ 64%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_error_unsupported_extension PASSED [ 64%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_error_vtt_without_cues PASSED [ 64%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_error_no_current PASSED [ 65%]
cli_anything/teams/tests/test_full_e2e.py::TestCLISubprocess::test_repl_scripted PASSED [ 65%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_import_folder_and_reimport PASSED [ 65%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_import_several_files_with_one_bad PASSED [ 66%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_import_single_status_and_date PASSED [ 66%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_output_option_rejected_in_batch PASSED [ 66%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_list_json_and_filters PASSED [ 67%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_list_human_table PASSED [ 67%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_list_empty PASSED [ 67%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_export_by_id PASSED [ 68%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_search_json PASSED [ 68%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_search_human PASSED [ 68%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_v1_transcript_listed_and_searched PASSED [ 68%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_nfd_and_nfc_names_align_and_share_id PASSED [ 69%]
cli_anything/teams/tests/test_full_e2e.py::TestLibraryCLI::test_repl_list_and_search PASSED [ 69%]
cli_anything/teams/tests/test_full_e2e.py::TestStage2CLI::test_help PASSED [ 69%]
cli_anything/teams/tests/test_full_e2e.py::TestStage2CLI::test_fetch_argument_errors PASSED [ 70%]
cli_anything/teams/tests/test_full_e2e.py::TestStage2CLI::test_status_and_logout_without_profile PASSED [ 70%]
cli_anything/teams/tests/test_full_e2e.py::TestStage2CLI::test_missing_extra PASSED [ 70%]
cli_anything/teams/tests/test_full_e2e.py::TestStage2CLI::test_state_permissions PASSED [ 71%]
cli_anything/teams/tests/test_full_e2e.py::TestStage2CLI::test_probe_synthetic_page PASSED [ 71%]
cli_anything/teams/tests/test_full_e2e.py::TestRealExport::test_real_vtt_aggregates SKIPPED [ 71%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_pattern[[Acme_RJ] - Portal do Aluno - Kickoff.vtt-expected0] PASSED [ 72%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_pattern[[ACME_RJ]- Portal do Aluno - Revis\xe3o.vtt-expected1] PASSED [ 72%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_pattern[[ Acme_RJ ]  -  Portal  do Aluno  -  Kickoff .vtt-expected2] PASSED [ 72%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_pattern[[acme_rj]-Portal do Aluno - Kickoff.docx-expected3] PASSED [ 72%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_pattern[[Lumen] - Metro-DF - Valida\xe7\xe3o.vtt-expected4] PASSED [ 73%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_pattern[[Lumen] - App - Sprint 3 - parte 2.vtt-expected5] PASSED [ 73%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_pattern[[Lumen] - App -Sprint 3.vtt-expected6] PASSED [ 73%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_not_pattern_leaves_fields_empty[reuniao_solta.vtt] PASSED [ 74%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_not_pattern_leaves_fields_empty[Acme - Portal - Kickoff.vtt] PASSED [ 74%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_not_pattern_leaves_fields_empty[[] - Portal - Kickoff.vtt] PASSED [ 74%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_not_pattern_leaves_fields_empty[[Acme] - Portal do Aluno.vtt] PASSED [ 75%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_not_pattern_leaves_fields_empty[[Acme] - Metro-DF.vtt] PASSED [ 75%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_not_pattern_leaves_fields_empty[[Acme] Portal - Kickoff.vtt] PASSED [ 75%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_not_pattern_leaves_fields_empty[] PASSED [ 76%]
cli_anything/teams/tests/test_library.py::TestCatalog::test_client_key_unifies_case_and_separators PASSED [ 76%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_date_arg PASSED [ 76%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_date_text[3 de outubro de 2026, 14:00-expected0] PASSED [ 77%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_date_text[3 de mar\xe7o de 2026-expected1] PASSED [ 77%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_date_text[October 3, 2026, 2:00PM-expected2] PASSED [ 77%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_date_text[3 October 2026-expected3] PASSED [ 77%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_date_text[2026-10-03-expected4] PASSED [ 78%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_date_text[25/04/2026 10:00-expected5] PASSED [ 78%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_date_text[4/25/2026 10:00 AM-expected6] PASSED [ 78%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_date_text[03/04/2026-None] PASSED [ 79%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_date_text[31 de fevereiro de 2026-None] PASSED [ 79%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_date_text[sem data aqui-None] PASSED [ 79%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_date_text[None-None] PASSED [ 80%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_vtt_date_is_estimated_from_mtime PASSED [ 80%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_manual_date_wins PASSED [ 80%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_docx_header_date PASSED [ 81%]
cli_anything/teams/tests/test_library.py::TestMeetingDate::test_unknown_date PASSED [ 81%]
cli_anything/teams/tests/test_library.py::TestSchemaV1::test_upgrade_with_source_present PASSED [ 81%]
cli_anything/teams/tests/test_library.py::TestSchemaV1::test_upgrade_without_source_has_no_date PASSED [ 81%]
cli_anything/teams/tests/test_library.py::TestSchemaV1::test_upgrade_with_changed_source_has_no_date PASSED [ 82%]
cli_anything/teams/tests/test_library.py::TestSchemaV1::test_unsupported_version PASSED [ 82%]
cli_anything/teams/tests/test_library.py::TestTextSearch::test_fold PASSED [ 82%]
cli_anything/teams/tests/test_library.py::TestTextSearch::test_literal_ignores_case_and_accents PASSED [ 83%]
cli_anything/teams/tests/test_library.py::TestTextSearch::test_literal_whitespace_and_special_chars PASSED [ 83%]
cli_anything/teams/tests/test_library.py::TestTextSearch::test_expanding_characters_keep_positions PASSED [ 83%]
cli_anything/teams/tests/test_library.py::TestTextSearch::test_regex PASSED [ 84%]
cli_anything/teams/tests/test_library.py::TestTextSearch::test_regex_empty_matches_ignored PASSED [ 84%]
cli_anything/teams/tests/test_library.py::TestTextSearch::test_errors PASSED [ 84%]
cli_anything/teams/tests/test_library.py::TestImport::test_import_then_kept PASSED [ 85%]
cli_anything/teams/tests/test_library.py::TestImport::test_changed_content_same_path_updates PASSED [ 85%]
cli_anything/teams/tests/test_library.py::TestImport::test_same_content_other_name_is_kept PASSED [ 85%]
cli_anything/teams/tests/test_library.py::TestImport::test_same_name_other_folder_other_content_is_new_entry PASSED [ 86%]
cli_anything/teams/tests/test_library.py::TestImport::test_date_change_updates_and_manual_date_is_preserved PASSED [ 86%]
cli_anything/teams/tests/test_library.py::TestImport::test_max_gap_kept_unless_given PASSED [ 86%]
cli_anything/teams/tests/test_library.py::TestImport::test_v1_entry_is_upgraded_on_reimport PASSED [ 86%]
cli_anything/teams/tests/test_library.py::TestImport::test_explicit_output_bypasses_library PASSED [ 87%]
cli_anything/teams/tests/test_library.py::TestImport::test_collect_sources PASSED [ 87%]
cli_anything/teams/tests/test_library.py::TestList::test_all_sorted_newest_first PASSED [ 87%]
cli_anything/teams/tests/test_library.py::TestList::test_undated_last PASSED [ 88%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters0-2] PASSED [ 88%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters1-2] PASSED [ 88%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters2-1] PASSED [ 89%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters3-2] PASSED [ 89%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters4-1] PASSED [ 89%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters5-1] PASSED [ 90%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters6-1] PASSED [ 90%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters7-1] PASSED [ 90%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters8-1] PASSED [ 90%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters9-3] PASSED [ 91%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters10-4] PASSED [ 91%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters11-3] PASSED [ 91%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters12-2] PASSED [ 92%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters13-1] PASSED [ 92%]
cli_anything/teams/tests/test_library.py::TestList::test_filters[filters14-1] PASSED [ 92%]
cli_anything/teams/tests/test_library.py::TestList::test_date_filter_excludes_and_counts_undated PASSED [ 93%]
cli_anything/teams/tests/test_library.py::TestList::test_broken_file_is_skipped PASSED [ 93%]
cli_anything/teams/tests/test_library.py::TestList::test_empty_library PASSED [ 93%]
cli_anything/teams/tests/test_library.py::TestList::test_resolve_id PASSED [ 94%]
cli_anything/teams/tests/test_library.py::TestSearch::test_accent_and_case_insensitive PASSED [ 94%]
cli_anything/teams/tests/test_library.py::TestSearch::test_hit_has_meeting_time_speaker PASSED [ 94%]
cli_anything/teams/tests/test_library.py::TestSearch::test_time_of_segment_inside_block PASSED [ 95%]
cli_anything/teams/tests/test_library.py::TestSearch::test_context PASSED [ 95%]
cli_anything/teams/tests/test_library.py::TestSearch::test_filters PASSED [ 95%]
cli_anything/teams/tests/test_library.py::TestSearch::test_regex PASSED  [ 95%]
cli_anything/teams/tests/test_library.py::TestSearch::test_limit PASSED  [ 96%]
cli_anything/teams/tests/test_library.py::TestSearch::test_no_hits_and_errors PASSED [ 96%]
cli_anything/teams/tests/test_library.py::TestSearch::test_v1_transcript_is_searched PASSED [ 96%]
cli_anything/teams/tests/test_library.py::TestUnicodeNames::test_strings_really_differ PASSED [ 97%]
cli_anything/teams/tests/test_library.py::TestUnicodeNames::test_id_and_fields_are_nfc[[O\u0301tica_SP] - Previsa\u0303o de Orc\u0327amentos - Reunia\u0303o de alinhamento.vtt] PASSED [ 97%]
cli_anything/teams/tests/test_library.py::TestUnicodeNames::test_id_and_fields_are_nfc[[\xd3tica_SP] - Previs\xe3o de Or\xe7amentos - Reuni\xe3o de alinhamento.vtt] PASSED [ 97%]
cli_anything/teams/tests/test_library.py::TestUnicodeNames::test_both_forms_give_same_id PASSED [ 98%]
cli_anything/teams/tests/test_library.py::TestUnicodeNames::test_resolve_id_accepts_both_forms PASSED [ 98%]
cli_anything/teams/tests/test_library.py::TestUnicodeNames::test_legacy_id_still_accessible PASSED [ 98%]
cli_anything/teams/tests/test_library.py::TestUnicodeNames::test_reimport_of_legacy_entry_is_not_duplicated PASSED [ 99%]
cli_anything/teams/tests/test_library.py::TestUnicodeNames::test_list_shows_nfc_for_legacy_entry PASSED [ 99%]
cli_anything/teams/tests/test_library.py::TestUnicodeNames::test_search_and_filters_unchanged PASSED [ 99%]
cli_anything/teams/tests/test_library.py::TestUnicodeNames::test_display_width PASSED [100%]

================== 321 passed, 1 skipped in 434.71s (0:07:14) ==================
```

- **321 aprovados, 0 falhos, 1 pulado** (322 coletados) em ~7 min; o pulado é o
  teste opcional com VTT real. `test_fetch.py`: 31 (21 sem navegador, 10 com o
  Chrome sobre o Teams sintético, ~6 min por causa das pausas de navegação).

### Limites e lacunas

- Depende da tela atual do Teams, do Outlook web e do player do Stream; qualquer
  mudança pode quebrar a leitura. O download manual da etapa 1 continua valendo.
- Reuniões maiores que ~620 falas não foram lidas; a rolagem leva ~1 s por passo
  de ~60 falas com a janela alta, então algo como 1.500 falas deve levar ~25 s,
  não verificado.
- Só pt-BR verificado (rótulos da agenda e horário falado); o inglês é suposição.
- Organizador de terceiros não foi visto na sessão real (todos os eventos
  testados eram do dono).

---

## Parte 10 — Apelido `sea-teams`

`setup.py` instala dois comandos para o mesmo `cli_anything.teams.teams_cli:main`:
`cli-anything-teams` (convenção do repositório) e `sea-teams`. Pacote, módulo,
pasta de dados, `CLI_ANYTHING_TEAMS_HOME`, esquema e skill não mudam. A linha
`Usage:`, o `--version` e as dicas ("rode '<programa> auth login'") mostram o
nome com que o programa foi chamado (`core/progname.py`).

Testes novos: `test_full_e2e.py::TestSeaTeamsAlias` (4, por `_resolve_cli("sea-teams")`:
ajuda e versão com o nome invocado e o mesmo corpo; mesmo JSON de
`transcript info`; mesma pasta de estado — importar por um nome e listar pelo
outro; mesmo erro e código de saída) e
`test_browser.py::TestProfileLock::test_prog_name_follows_invocation`.

```bash
CLI_ANYTHING_FORCE_INSTALLED=1 python -m pytest cli_anything/teams/tests -v --tb=short
```

```
cli_anything/teams/tests/test_browser.py::TestProfileLock::test_prog_name_follows_invocation PASSED [ 18%]
cli_anything/teams/tests/test_full_e2e.py::TestSeaTeamsAlias::test_help_and_version_show_invoked_name PASSED [ 70%]
cli_anything/teams/tests/test_full_e2e.py::TestSeaTeamsAlias::test_same_json_result PASSED [ 71%]
cli_anything/teams/tests/test_full_e2e.py::TestSeaTeamsAlias::test_same_state_folder PASSED [ 71%]
cli_anything/teams/tests/test_full_e2e.py::TestSeaTeamsAlias::test_errors_identical PASSED [ 71%]
================== 326 passed, 1 skipped in 444.34s (0:07:24) ==================
```

- **326 aprovados, 0 falhos, 1 pulado** (327 coletados); o pulado é o teste
  opcional com VTT real.
- Instalação com `uv tool`: "Installed 2 executables: cli-anything-teams, sea-teams";
  `transcript list --json` idêntico pelos dois nomes; `sea-teams auth status` responde.
- A lista de conferência `cli-anything-plugin/commands/validate.md` exige a
  entrada `cli-anything-<software>=cli_anything.<software>.<software>_cli:main`,
  que continua presente; não há validador automático de `console_scripts` no
  repositório, e nada nele proíbe uma entrada adicional.
