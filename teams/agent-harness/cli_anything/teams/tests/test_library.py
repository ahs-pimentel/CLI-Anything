"""Unit tests for the library features: catalog, meeting date, folding, list, search, import.

Synthetic data only (see tests/fixtures/build_fixtures.py, LIBRARY_MEETINGS).
"""

from __future__ import annotations

import json
import os
import shutil
import unicodedata
from datetime import date, datetime

import pytest

from cli_anything.teams.core import library, meeting_meta, session, textsearch, transcript
from cli_anything.teams.core.model import SCHEMA_VERSION, TranscriptError
from cli_anything.teams.tests.fixtures.build_fixtures import (
    LIBRARY_MEETINGS, build_simple_vtt, write_library_fixtures,
)

FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures")
VTT = os.path.join(FIXTURES, "reuniao_sintetica.vtt")
DOCX_MODERN = os.path.join(FIXTURES, "reuniao_atual.docx")

KICKOFF = "[Acme_RJ] - Portal do Aluno - Kickoff.vtt"
REVISAO = "[ACME_RJ]- Portal do Aluno - Revisão de requisitos.vtt"
FROTA = "[Lumen] - App de Frota - Homologação final .vtt"
SOLTA = "reuniao_solta.vtt"

MTIMES = {KICKOFF: "2026-03-02T10:00:00", REVISAO: "2026-03-16T15:30:00",
          FROTA: "2026-04-01T09:00:00", SOLTA: "2026-02-20T08:00:00"}


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CLI_ANYTHING_TEAMS_HOME", str(tmp_path / "state"))


def _set_mtime(path, iso):
    ts = datetime.fromisoformat(iso).timestamp()
    os.utime(path, (ts, ts))


@pytest.fixture
def raw(tmp_path):
    paths = write_library_fixtures(str(tmp_path / "downloads"))
    for name, iso in MTIMES.items():
        _set_mtime(paths[name], iso)
    return paths


@pytest.fixture
def lib(raw):
    for p in raw.values():
        library.import_into_library(p)
    return raw


# ── catalog from file name ───────────────────────────────────────
class TestCatalog:
    @pytest.mark.parametrize("name, expected", [
        ("[Acme_RJ] - Portal do Aluno - Kickoff.vtt", ("Acme_RJ", "Portal do Aluno", "Kickoff")),
        ("[ACME_RJ]- Portal do Aluno - Revisão.vtt", ("ACME_RJ", "Portal do Aluno", "Revisão")),
        ("[ Acme_RJ ]  -  Portal  do Aluno  -  Kickoff .vtt", ("Acme_RJ", "Portal do Aluno", "Kickoff")),
        ("[acme_rj]-Portal do Aluno - Kickoff.docx", ("acme_rj", "Portal do Aluno", "Kickoff")),
        ("[Lumen] - Metro-DF - Validação.vtt", ("Lumen", "Metro-DF", "Validação")),
        ("[Lumen] - App - Sprint 3 - parte 2.vtt", ("Lumen", "App", "Sprint 3 - parte 2")),
        ("[Lumen] - App -Sprint 3.vtt", ("Lumen", "App", "Sprint 3")),
    ])
    def test_pattern(self, name, expected):
        cat = meeting_meta.parse_catalog(name)
        assert (cat["client"], cat["project"], cat["subject"]) == expected
        assert cat["from"] == "file_name"

    @pytest.mark.parametrize("name", [
        "reuniao_solta.vtt",
        "Acme - Portal - Kickoff.vtt",          # no brackets
        "[] - Portal - Kickoff.vtt",            # empty client
        "[Acme] - Portal do Aluno.vtt",         # no subject
        "[Acme] - Metro-DF.vtt",                # hyphen without spaces is not a separator
        "[Acme] Portal - Kickoff.vtt",          # no hyphen after the bracket
        "",
    ])
    def test_not_pattern_leaves_fields_empty(self, name):
        cat = meeting_meta.parse_catalog(name)
        assert cat == {"client": None, "project": None, "subject": None,
                       "client_key": None, "from": None}

    def test_client_key_unifies_case_and_separators(self):
        a = meeting_meta.parse_catalog("[Acme_RJ] - P - S.vtt")["client_key"]
        b = meeting_meta.parse_catalog("[ACME RJ] - P - S.vtt")["client_key"]
        assert a == b == "acme rj"


# ── meeting date ─────────────────────────────────────────────────
class TestMeetingDate:
    def test_date_arg(self):
        assert meeting_meta.parse_date_arg("2026-03-02") == date(2026, 3, 2)
        for bad in ("02/03/2026", "2026-13-01", "ontem"):
            with pytest.raises(TranscriptError, match="AAAA-MM-DD"):
                meeting_meta.parse_date_arg(bad)

    @pytest.mark.parametrize("text, expected", [
        ("3 de outubro de 2026, 14:00", date(2026, 10, 3)),
        ("3 de março de 2026", date(2026, 3, 3)),
        ("October 3, 2026, 2:00PM", date(2026, 10, 3)),
        ("3 October 2026", date(2026, 10, 3)),
        ("2026-10-03", date(2026, 10, 3)),
        ("25/04/2026 10:00", date(2026, 4, 25)),
        ("4/25/2026 10:00 AM", date(2026, 4, 25)),
        ("03/04/2026", None),          # ambiguous day/month
        ("31 de fevereiro de 2026", None),
        ("sem data aqui", None),
        (None, None),
    ])
    def test_date_text(self, text, expected):
        assert meeting_meta.parse_date_text(text) == expected

    def test_vtt_date_is_estimated_from_mtime(self, raw):
        doc = transcript.import_file(raw[KICKOFF])
        d = doc["meeting"]["date"]
        assert d["value"] == "2026-03-02" and d["source"] == "source_mtime" and d["estimated"] is True
        assert d["datetime"].startswith("2026-03-02T10:00:00")
        assert doc["source"]["mtime"] == d["datetime"]
        assert doc["schema_version"] == SCHEMA_VERSION == 2

    def test_manual_date_wins(self, raw):
        d = transcript.import_file(raw[KICKOFF], meeting_date=date(2026, 2, 27))["meeting"]["date"]
        assert d == {"value": "2026-02-27", "datetime": None, "source": "manual", "estimated": False}

    def test_docx_header_date(self):
        d = transcript.import_file(DOCX_MODERN)["meeting"]["date"]
        assert d["value"] == "2026-10-03" and d["source"] == "transcript" and not d["estimated"]

    def test_unknown_date(self):
        assert meeting_meta.resolve_date({}, None) == {
            "value": None, "datetime": None, "source": None, "estimated": False}
        assert meeting_meta.date_label(None) == "sem data"
        assert meeting_meta.date_label(meeting_meta.make_date(date(2026, 1, 2), "source_mtime")) == "~2026-01-02"
        assert meeting_meta.date_label(meeting_meta.make_date(date(2026, 1, 2), "manual")) == "2026-01-02"


# ── schema v1 compatibility ──────────────────────────────────────
def _as_v1(doc):
    v1 = json.loads(json.dumps(doc))
    v1["schema_version"] = 1
    v1["meeting"].pop("date")
    v1["meeting"].pop("catalog")
    v1["source"].pop("mtime")
    return v1


class TestSchemaV1:
    def test_upgrade_with_source_present(self, raw, tmp_path):
        v1 = _as_v1(transcript.import_file(raw[KICKOFF]))
        path = transcript.save_document(v1, str(tmp_path / "v1.json"))
        doc = transcript.load_document(path)
        assert doc["migrated_from_schema_version"] == 1
        assert doc["meeting"]["catalog"]["client"] == "Acme_RJ"
        assert doc["meeting"]["date"]["value"] == "2026-03-02"
        assert doc["meeting"]["date"]["estimated"] is True
        # the file on disk is untouched
        assert json.load(open(path, encoding="utf-8"))["schema_version"] == 1

    def test_upgrade_without_source_has_no_date(self, raw, tmp_path):
        v1 = _as_v1(transcript.import_file(raw[KICKOFF]))
        os.remove(raw[KICKOFF])
        doc = meeting_meta.upgrade_document(v1)
        assert doc["meeting"]["date"]["value"] is None
        assert doc["meeting"]["catalog"]["project"] == "Portal do Aluno"

    def test_upgrade_with_changed_source_has_no_date(self, raw):
        v1 = _as_v1(transcript.import_file(raw[KICKOFF]))
        with open(raw[KICKOFF], "a", encoding="utf-8") as f:
            f.write("\r\n")
        assert meeting_meta.upgrade_document(v1)["meeting"]["date"]["value"] is None

    def test_unsupported_version(self, tmp_path):
        doc = transcript.import_file(VTT)
        doc["schema_version"] = 99
        path = transcript.save_document(doc, str(tmp_path / "x.json"))
        with pytest.raises(TranscriptError, match="não suportada"):
            transcript.load_document(path)


# ── folding / matching ───────────────────────────────────────────
class TestTextSearch:
    def test_fold(self):
        assert textsearch.fold("Homologação ÇÃO") == "homologacao cao"
        assert textsearch.fold_key("Acme_RJ  -x") == "acme rj x"

    def test_literal_ignores_case_and_accents(self):
        p = textsearch.compile_query("homologação")
        text = "Plano de HOMOLOGACAO e Homologação."
        assert [text[s:e] for s, e in textsearch.find_spans(p, text)] == ["HOMOLOGACAO", "Homologação"]
        p = textsearch.compile_query("HOMOLOGACAO")
        assert len(textsearch.find_spans(p, text)) == 2

    def test_literal_whitespace_and_special_chars(self):
        p = textsearch.compile_query("  ambiente   de testes? ")
        assert textsearch.find_spans(p, "o ambiente de testes? sim") == [(2, 21)]
        p = textsearch.compile_query("e-mail (1)")
        assert textsearch.find_spans(p, "o E-MAIL (1) chegou") == [(2, 12)]

    def test_expanding_characters_keep_positions(self):
        text = "Straße ﬁnal açúcar"
        spans = textsearch.find_spans(textsearch.compile_query("strasse"), text)
        assert [text[s:e] for s, e in spans] == ["Straße"]
        spans = textsearch.find_spans(textsearch.compile_query("final acucar"), text)
        assert [text[s:e] for s, e in spans] == ["ﬁnal açúcar"]

    def test_regex(self):
        p = textsearch.compile_query(r"homolog\w+\s+final", regex=True)
        text = "Começamos a Homologação final hoje"
        assert [text[s:e] for s, e in textsearch.find_spans(p, text)] == ["Homologação final"]
        p = textsearch.compile_query(r"homologação|matrícula", regex=True)
        assert len(textsearch.find_spans(p, "HOMOLOGACAO e matricula")) == 2

    def test_regex_empty_matches_ignored(self):
        assert textsearch.find_spans(textsearch.compile_query("x*", regex=True), "abc") == []

    def test_errors(self):
        with pytest.raises(TranscriptError, match="expressão regular"):
            textsearch.compile_query("(abc", regex=True)
        with pytest.raises(TranscriptError, match="texto para buscar"):
            textsearch.compile_query("   ")


# ── import into the library ──────────────────────────────────────
class TestImport:
    def test_import_then_kept(self, raw):
        first = library.import_into_library(raw[KICKOFF])
        assert first["status"] == "imported"
        assert os.path.dirname(first["path"]) == library.library_dir()
        again = library.import_into_library(raw[KICKOFF])
        assert again["status"] == "kept" and again["path"] == first["path"]
        assert len(os.listdir(library.library_dir())) == 1

    def test_changed_content_same_path_updates(self, raw):
        first = library.import_into_library(raw[KICKOFF])
        with open(raw[KICKOFF], "w", encoding="utf-8", newline="") as f:
            f.write(build_simple_vtt(LIBRARY_MEETINGS[KICKOFF][:3]))
        res = library.import_into_library(raw[KICKOFF])
        assert res["status"] == "updated" and res["path"] == first["path"]
        assert "mudou" in res["reason"]
        assert res["doc"]["stats"]["segment_count"] == 3
        assert res["doc"]["first_imported_at"] == first["doc"]["imported_at"]

    def test_same_content_other_name_is_kept(self, raw, tmp_path):
        library.import_into_library(raw[KICKOFF])
        copy = str(tmp_path / "Kickoff (1).vtt")
        shutil.copyfile(raw[KICKOFF], copy)
        res = library.import_into_library(copy)
        assert res["status"] == "kept" and "Kickoff.vtt" in res["reason"]
        assert len(os.listdir(library.library_dir())) == 1

    def test_same_name_other_folder_other_content_is_new_entry(self, raw, tmp_path):
        a = library.import_into_library(raw[KICKOFF])
        other_dir = tmp_path / "outra"
        other_dir.mkdir()
        other = other_dir / KICKOFF
        other.write_text(build_simple_vtt(LIBRARY_MEETINGS[SOLTA]), encoding="utf-8", newline="")
        b = library.import_into_library(str(other))
        assert b["status"] == "imported" and b["path"] != a["path"]
        assert b["path"].endswith("-2.json")

    def test_date_change_updates_and_manual_date_is_preserved(self, raw):
        library.import_into_library(raw[KICKOFF])
        res = library.import_into_library(raw[KICKOFF], meeting_date=date(2026, 2, 27))
        assert res["status"] == "updated" and "data" in res["reason"]
        assert library.import_into_library(raw[KICKOFF], meeting_date=date(2026, 2, 27))["status"] == "kept"
        res = library.import_into_library(raw[KICKOFF], force=True)
        assert res["status"] == "updated" and res["reason"] == "--force"
        stored = transcript.load_document(res["path"])["meeting"]["date"]
        assert stored["value"] == "2026-02-27" and stored["source"] == "manual"

    def test_max_gap_kept_unless_given(self, raw):
        library.import_into_library(raw[KICKOFF], max_gap=0)
        assert library.import_into_library(raw[KICKOFF])["status"] == "kept"
        res = library.import_into_library(raw[KICKOFF], max_gap=10)
        assert res["status"] == "updated" and "--max-gap" in res["reason"]

    def test_v1_entry_is_upgraded_on_reimport(self, raw):
        doc = _as_v1(transcript.import_file(raw[KICKOFF]))
        path = transcript.save_document(doc, session.default_output_path(raw[KICKOFF]))
        res = library.import_into_library(raw[KICKOFF])
        assert res["status"] == "updated" and "v2" in res["reason"] and res["path"] == path
        assert json.load(open(path, encoding="utf-8"))["schema_version"] == 2

    def test_explicit_output_bypasses_library(self, raw, tmp_path):
        out = str(tmp_path / "fora.json")
        assert library.import_into_library(raw[KICKOFF], output=out)["status"] == "imported"
        assert library.import_into_library(raw[KICKOFF], output=out)["status"] == "updated"
        assert not os.path.isdir(library.library_dir())

    def test_collect_sources(self, raw, tmp_path):
        folder = os.path.dirname(raw[KICKOFF])
        sub = os.path.join(folder, "sub")
        os.makedirs(sub)
        shutil.copyfile(VTT, os.path.join(sub, "outra.vtt"))
        open(os.path.join(folder, "notas.txt"), "w").close()
        open(os.path.join(folder, ".oculto.vtt"), "w").close()
        files, errors = library.collect_sources([folder])
        assert len(files) == 4 and not errors
        files, _ = library.collect_sources([folder, raw[KICKOFF]], recursive=True)
        assert len(files) == 5  # explicit duplicate not repeated
        empty = tmp_path / "vazia"
        empty.mkdir()
        files, errors = library.collect_sources([str(empty), "x.srt"])
        assert files == ["x.srt"] and "sem arquivos" in errors[0]["error"]


# ── list ─────────────────────────────────────────────────────────
class TestList:
    def test_all_sorted_newest_first(self, lib):
        data = library.list_entries()
        assert data["count"] == data["total_in_library"] == 4
        dates = [e["date"]["value"] for e in data["transcripts"]]
        assert dates == ["2026-04-01", "2026-03-16", "2026-03-02", "2026-02-20"]
        first = data["transcripts"][0]
        assert (first["client"], first["project"], first["subject"]) == ("Lumen", "App de Frota", "Homologação final")
        assert first["utterance_count"] == 3 and first["speaker_count"] == 2
        assert set(first["speakers"]) == {"Otávio Lins", "Helena Prado"}
        solta = data["transcripts"][-1]
        assert solta["client"] is None and solta["title"] == "reuniao_solta"

    def test_undated_last(self, lib, tmp_path):
        v1 = _as_v1(transcript.import_file(lib[SOLTA]))
        v1["source"]["path"] = "/nao/existe/mais.vtt"
        transcript.save_document(v1, os.path.join(library.library_dir(), "antiga.json"))
        data = library.list_entries()
        assert data["transcripts"][-1]["id"] == "antiga"
        assert data["transcripts"][-1]["date"]["value"] is None
        assert data["transcripts"][-1]["stored_schema_version"] == 1

    @pytest.mark.parametrize("filters, expected", [
        (dict(client="acme rj"), 2),
        (dict(client="ACME_RJ"), 2),
        (dict(client="lumen"), 1),
        (dict(project="portal do aluno"), 2),
        (dict(project="frota"), 1),
        (dict(meeting="revisao"), 1),
        (dict(meeting="reuniao_solta"), 1),
        (dict(meeting="homologacao final"), 1),
        (dict(speakers=("otavio",)), 1),
        (dict(speakers=("rita moreira",)), 3),
        (dict(speakers=("otavio", "rita")), 4),
        (dict(since=date(2026, 3, 2)), 3),
        (dict(until=date(2026, 3, 2)), 2),
        (dict(since=date(2026, 3, 3), until=date(2026, 3, 31)), 1),
        (dict(client="acme", speakers=("helena",), since=date(2026, 3, 10)), 1),
    ])
    def test_filters(self, lib, filters, expected):
        assert library.list_entries(library.Filters(**filters))["count"] == expected

    def test_date_filter_excludes_and_counts_undated(self, lib):
        v1 = _as_v1(transcript.import_file(lib[SOLTA]))
        v1["source"]["path"] = "/nao/existe/mais.vtt"
        transcript.save_document(v1, os.path.join(library.library_dir(), "antiga.json"))
        data = library.list_entries(library.Filters(since=date(2000, 1, 1)))
        assert data["count"] == 4 and data["excluded_without_date"] == 1

    def test_broken_file_is_skipped(self, lib):
        with open(os.path.join(library.library_dir(), "quebrado.json"), "w") as f:
            f.write("{")
        data = library.list_entries()
        assert data["count"] == 4 and len(data["skipped"]) == 1
        assert "JSON inválido" in data["skipped"][0]["reason"]

    def test_empty_library(self):
        data = library.list_entries()
        assert data["count"] == 0 and data["transcripts"] == []

    def test_resolve_id(self, lib):
        entry = library.list_entries()["transcripts"][0]
        assert library.resolve_id(entry["id"]) == entry["path"]
        assert library.resolve_id("nao-existe") is None


# ── search ───────────────────────────────────────────────────────
class TestSearch:
    def test_accent_and_case_insensitive(self, lib):
        data = library.search("homologação")
        assert data["total_hits"] == 4 and data["meeting_count"] == 3
        texts = [h["matches"][0]["text"] for m in data["results"] for h in m["hits"]]
        assert sorted(texts) == sorted(["homologação", "Homologação", "homologação", "HOMOLOGACAO"])
        assert library.search("HOMOLOGACAO")["total_hits"] == 4

    def test_hit_has_meeting_time_speaker(self, lib):
        data = library.search("ambiente de testes")
        (m,) = data["results"]
        assert m["meeting"]["subject"] == "Kickoff"
        (hit,) = m["hits"]
        assert hit["display_name"] == "Caio Nunes" and hit["time"] == pytest.approx(80.0)

    def test_time_of_segment_inside_block(self, lib):
        # Rita's two cues (60 s and 64.5 s) form one block; the hit is in the second cue
        (m,) = library.search("fim do mês")["results"]
        (hit,) = m["hits"]
        assert hit["start"] == pytest.approx(60.0) and hit["time"] == pytest.approx(64.5)

    def test_context(self, lib):
        (m,) = library.search("ambiente de testes", context=1)["results"]
        (hit,) = m["hits"]
        assert [b["display_name"] for b in hit["context_before"]] == ["Rita Moreira"]
        assert [b["display_name"] for b in hit["context_after"]] == ["Helena Prado"]
        (m,) = library.search("Combinamos o escopo", context=5)["results"]
        assert m["hits"][0]["context_before"] == []          # never crosses meetings

    def test_filters(self, lib):
        assert library.search("homologação", library.Filters(client="acme"))["total_hits"] == 2
        assert library.search("homologação", library.Filters(speakers=("otavio",)))["total_hits"] == 2
        assert library.search("homologação", library.Filters(since=date(2026, 3, 10)))["total_hits"] == 3
        assert library.search("homologação", library.Filters(meeting="kickoff"))["total_hits"] == 1

    def test_regex(self, lib):
        assert library.search(r"homolog\w+ final", regex=True)["total_hits"] == 1
        assert library.search(r"matr[ií]cula|cadastro", regex=True)["total_occurrences"] == 3

    def test_limit(self, lib):
        data = library.search("homologação", limit=2)
        assert data["returned_hits"] == 2 and data["total_hits"] == 4 and data["truncated"]
        assert sum(len(m["hits"]) for m in data["results"]) == 2
        assert not library.search("homologação", limit=None)["truncated"]

    def test_no_hits_and_errors(self, lib):
        data = library.search("inexistente xyz")
        assert data["total_hits"] == 0 and data["results"] == [] and data["searched_transcripts"] == 4
        with pytest.raises(TranscriptError):
            library.search("a", context=-1)
        with pytest.raises(TranscriptError):
            library.search("a", limit=0)

    def test_v1_transcript_is_searched(self, lib):
        for name in os.listdir(library.library_dir()):
            os.remove(os.path.join(library.library_dir(), name))
        v1 = _as_v1(transcript.import_file(lib[FROTA]))
        transcript.save_document(v1, os.path.join(library.library_dir(), "frota_v1.json"))
        data = library.search("homologação")
        assert data["total_hits"] == 2
        assert data["results"][0]["meeting"]["stored_schema_version"] == 1
        assert data["results"][0]["meeting"]["client"] == "Lumen"


# ── decomposed (NFD) vs composed (NFC) file names ────────────────
NAME = "[Ótica_SP] - Previsão de Orçamentos - Reunião de alinhamento.vtt"
NFD_NAME = unicodedata.normalize("NFD", NAME)
NFC_NAME = unicodedata.normalize("NFC", NAME)


def _write_named(directory, name, cues):
    os.makedirs(directory, exist_ok=True)
    path = os.path.join(directory, name)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(build_simple_vtt(cues))
    return path


class TestUnicodeNames:
    def test_strings_really_differ(self):
        assert NFD_NAME != NFC_NAME and len(NFD_NAME) > len(NFC_NAME)

    @pytest.mark.parametrize("name", [NFD_NAME, NFC_NAME])
    def test_id_and_fields_are_nfc(self, name, tmp_path):
        path = _write_named(str(tmp_path / "d"), name, LIBRARY_MEETINGS[KICKOFF])
        res = library.import_into_library(path)
        assert library.entry_id(res["path"]) == "Ótica_SP_-_Previsão_de_Orçamentos_-_Reunião_de_alinhamento"
        meeting = res["doc"]["meeting"]
        assert meeting["title"] == unicodedata.normalize("NFC", meeting["title"])
        assert meeting["title"].startswith("[Ótica_SP] - Previsão")
        cat = meeting["catalog"]
        assert (cat["client"], cat["project"], cat["subject"]) == (
            "Ótica_SP", "Previsão de Orçamentos", "Reunião de alinhamento")

    def test_both_forms_give_same_id(self, tmp_path):
        a = session.default_output_path("/x/" + NFD_NAME)
        b = session.default_output_path("/x/" + NFC_NAME)
        assert a == b and "Previsa_o" not in a

    def test_resolve_id_accepts_both_forms(self, tmp_path):
        path = _write_named(str(tmp_path / "d"), NFD_NAME, LIBRARY_MEETINGS[KICKOFF])
        stored = library.import_into_library(path)["path"]
        ident = library.entry_id(stored)
        assert library.resolve_id(unicodedata.normalize("NFD", ident)) == stored
        assert library.resolve_id(unicodedata.normalize("NFC", ident)) == stored

    def _legacy_entry(self, tmp_path):
        """Entry as written by the previous version: id split at NFD accents."""
        path = _write_named(str(tmp_path / "d"), NFD_NAME, LIBRARY_MEETINGS[KICKOFF])
        doc = transcript.import_file(path)
        doc["meeting"]["title"] = os.path.splitext(NFD_NAME)[0]
        legacy_id = "O_tica_SP_-_Previsa_o_de_Orc_amentos_-_Reunia_o_de_alinhamento"
        stored = transcript.save_document(doc, os.path.join(library.library_dir(), legacy_id + ".json"))
        return path, stored, legacy_id

    def test_legacy_id_still_accessible(self, tmp_path):
        _, stored, legacy_id = self._legacy_entry(tmp_path)
        assert library.resolve_id(legacy_id) == stored
        assert library.resolve_id("Ótica_SP_-_Previsão_de_Orçamentos_-_Reunião_de_alinhamento") == stored

    def test_reimport_of_legacy_entry_is_not_duplicated(self, tmp_path):
        path, stored, _ = self._legacy_entry(tmp_path)
        for name in (path, os.path.join(os.path.dirname(path), NFC_NAME)):
            res = library.import_into_library(name)
            assert res["status"] in ("kept", "updated") and res["path"] == stored
        assert os.listdir(library.library_dir()) == [os.path.basename(stored)]

    def test_list_shows_nfc_for_legacy_entry(self, tmp_path):
        self._legacy_entry(tmp_path)
        (entry,) = library.list_entries()["transcripts"]
        assert entry["title"] == unicodedata.normalize("NFC", entry["title"])
        assert entry["project"] == "Previsão de Orçamentos"

    def test_search_and_filters_unchanged(self, tmp_path):
        self._legacy_entry(tmp_path)
        assert library.list_entries(library.Filters(project="previsao de orcamentos"))["count"] == 1
        assert library.list_entries(library.Filters(
            project=unicodedata.normalize("NFD", "Previsão")))["count"] == 1
        assert library.search("homologação")["total_hits"] == 1

    def test_display_width(self):
        assert textsearch.display_width(unicodedata.normalize("NFD", "Orçamentos")) == 10
        assert textsearch.display_width(unicodedata.normalize("NFC", "Orçamentos")) == 10
        assert textsearch.display_width("会議") == 4
        assert textsearch.loose_key("Previsa_o") == textsearch.loose_key("Previsão") == "previsao"
