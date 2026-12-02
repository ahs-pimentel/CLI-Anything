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
