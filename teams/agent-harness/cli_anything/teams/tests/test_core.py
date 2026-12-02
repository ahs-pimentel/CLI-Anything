"""Unit tests for cli-anything-teams core modules (synthetic data only)."""

from __future__ import annotations

import json
import os
import zipfile

import pytest

from cli_anything.teams.core import docx_parser, export, normalizer, session, timecode, transcript
from cli_anything.teams.core.model import SCHEMA, ParseResult, Segment, TranscriptError
from cli_anything.teams.core.vtt_parser import decode_text, parse_payload, parse_vtt_file, parse_vtt_text
from cli_anything.teams.tests.fixtures.build_fixtures import (
    CLASSIC_PARAGRAPHS, VTT_CUES, build_vtt, make_docx,
)

FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures")
VTT = os.path.join(FIXTURES, "reuniao_sintetica.vtt")
DOCX_CLASSIC = os.path.join(FIXTURES, "reuniao_classica.docx")
DOCX_MODERN = os.path.join(FIXTURES, "reuniao_atual.docx")
GUID = "3f2a9c1e-7b4d-4e8a-9c2f-5d6e7f8a9b0c"


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CLI_ANYTHING_TEAMS_HOME", str(tmp_path / "state"))


def write(tmp_path, name, data):
    path = tmp_path / name
    if isinstance(data, str):
        data = data.encode("utf-8")
    path.write_bytes(data)
    return str(path)


def seg(start, end, speaker, text="x", key=None):
    return Segment(start=start, end=end, text=text, speaker=speaker, utterance_key=key)


# ── timecode ─────────────────────────────────────────────────────
class TestTimecode:
    def test_vtt_full(self):
        assert timecode.parse_vtt_timestamp("01:02:03.456") == pytest.approx(3723.456)

    def test_vtt_without_hours(self):
        assert timecode.parse_vtt_timestamp("02:03.500") == pytest.approx(123.5)

    def test_vtt_comma(self):
        assert timecode.parse_vtt_timestamp("00:00:01,250") == pytest.approx(1.25)

    @pytest.mark.parametrize("bad", ["", "abc", "00:61:00.000", "1:2", "00:00:00.0000"])
    def test_vtt_invalid(self, bad):
        with pytest.raises(timecode.TimecodeError):
            timecode.parse_vtt_timestamp(bad)

    def test_clock_classic_short_fraction(self):
        assert timecode.parse_clock("0:0:2.90") == pytest.approx(2.9)

    def test_clock_minutes_seconds(self):
        assert timecode.parse_clock("1:02") == 62
        assert timecode.parse_clock("62:10") == 3730

    def test_clock_invalid(self):
        with pytest.raises(timecode.TimecodeError):
            timecode.parse_clock("0:75")

    def test_format(self):
        assert timecode.format_hms(312.98) == "00:05:12"
        assert timecode.format_hms(None) == "--:--:--"
        assert timecode.format_vtt(3723.456) == "01:02:03.456"
        assert timecode.format_duration(3723) == "1h 02min 03s"
        assert timecode.format_duration(65) == "1min 05s"
        assert timecode.format_duration(4) == "4s"


# ── VTT parser ───────────────────────────────────────────────────
class TestVttParser:
    def test_fixture_structure(self):
        r = parse_vtt_file(VTT)
        assert r.layout == "teams-vtt"
        assert len(r.segments) == len(VTT_CUES)
        assert r.warnings == []
        first = r.segments[0]
        assert first.speaker == "Ana Beatriz Conceição - 4821"
        assert first.text == "Bom dia, pessoal. Vamos começar a revisão do cronograma do portal de inscrições."
        assert first.utterance_key == f"{GUID}/1"
        assert first.cue_id == f"{GUID}/1-0"
        assert first.start == pytest.approx(312.48)

    def test_fixture_is_crlf_without_bom(self):
        data = open(VTT, "rb").read()
        assert not data.startswith(b"\xef\xbb\xbf")
        assert b"\r\n" in data and data.count(b"\n") == data.count(b"\r\n")

    def test_bom_and_lf(self, tmp_path):
        text = build_vtt().replace("\r\n", "\n")
        path = write(tmp_path, "a.vtt", b"\xef\xbb\xbf" + text.encode("utf-8"))
        r = parse_vtt_file(path)
        assert len(r.segments) == len(VTT_CUES)
        assert r.segments[0].speaker.startswith("Ana")

    def test_lone_cr(self):
        r = parse_vtt_text(build_vtt().replace("\r\n", "\r"))
        assert len(r.segments) == len(VTT_CUES)

    def test_empty_file(self, tmp_path):
        with pytest.raises(TranscriptError, match="vazio"):
            parse_vtt_file(write(tmp_path, "e.vtt", b""))

    def test_whitespace_and_bom_only(self, tmp_path):
        with pytest.raises(TranscriptError, match="vazio"):
            parse_vtt_file(write(tmp_path, "e.vtt", b"\xef\xbb\xbf \r\n\r\n"))

    def test_header_only(self):
        with pytest.raises(TranscriptError, match="nenhuma fala"):
            parse_vtt_text("WEBVTT\r\n\r\n")

    def test_missing_header_warns(self):
        r = parse_vtt_text("00:00:01.000 --> 00:00:02.000\n<v Ana>Oi</v>\n")
        assert r.segments[0].text == "Oi"
        assert any("WEBVTT ausente" in w for w in r.warnings)

    def test_not_vtt(self):
        with pytest.raises(TranscriptError, match="não parece ser WebVTT"):
            parse_vtt_text("apenas um texto qualquer\nsem horários\n")

    def test_note_and_style_blocks_skipped(self):
        text = ("WEBVTT\n\nNOTE comentário\nqualquer\n\nSTYLE\n::cue { color: red }\n\n"
                "00:00:01.000 --> 00:00:02.000\n<v Ana>Oi</v>\n")
        r = parse_vtt_text(text)
        assert [s.text for s in r.segments] == ["Oi"]

    def test_cue_without_speaker(self):
        r = parse_vtt_text("WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nTexto sem voz\n")
        assert r.segments[0].speaker is None
        assert r.segments[0].text == "Texto sem voz"
        assert r.layout == "webvtt"

    def test_cue_settings_ignored(self):
        r = parse_vtt_text("WEBVTT\n\n00:00:01.000 --> 00:00:02.000 align:start line:90%\n<v Ana>Oi</v>\n")
        assert r.segments[0].end == pytest.approx(2.0)

    def test_end_before_start_is_error(self):
        with pytest.raises(TranscriptError, match="linha 3"):
            parse_vtt_text("WEBVTT\n\n00:00:05.000 --> 00:00:02.000\n<v Ana>Oi</v>\n")

    def test_bad_timestamp_is_error(self):
        with pytest.raises(TranscriptError, match="linha 3"):
            parse_vtt_text("WEBVTT\n\n00:00:xx.000 --> 00:00:02.000\n<v Ana>Oi</v>\n")

    def test_orphan_text_appended_with_warning(self):
        text = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ana>Primeira parte\n\ncontinuação</v>\n"
        r = parse_vtt_text(text)
        assert r.segments[0].text == "Primeira parte continuação"
        assert any("anexado" in w for w in r.warnings)

    def test_two_lines_before_timing_is_error(self):
        with pytest.raises(TranscriptError, match="identificador"):
            parse_vtt_text("WEBVTT\n\nid1\nid2\n00:00:01.000 --> 00:00:02.000\nOi\n")

    def test_non_utf8_is_error(self):
        with pytest.raises(TranscriptError, match="UTF-8"):
            decode_text("WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nAção\n".encode("latin-1"))

    def test_generic_id_has_no_utterance_key(self):
        r = parse_vtt_text("WEBVTT\n\n1\n00:00:01.000 --> 00:00:02.000\n<v Ana>Oi</v>\n")
        assert r.segments[0].cue_id == "1"
        assert r.segments[0].utterance_key is None


class TestPayload:
    def test_multiline_voice(self):
        assert parse_payload("<v João Araújo>linha um\nlinha dois</v>") == [("João Araújo", "linha um linha dois")]

    def test_voice_with_class_and_entities(self):
        assert parse_payload("<v.loud Ana &amp; Cia>R&amp;D &lt;ok&gt;</v>") == [("Ana & Cia", "R&D <ok>")]

    def test_multiple_voices(self):
        assert parse_payload("<v Ana>Oi</v> <v Beto>Olá</v>") == [("Ana", "Oi"), ("Beto", "Olá")]

    def test_voice_without_close(self):
        assert parse_payload("<v Ana>Oi tudo bem") == [("Ana", "Oi tudo bem")]

    def test_styling_tags_removed(self):
        assert parse_payload("<v Ana><i>Oi</i> <c.x>gente</c> <00:00:01.000>sim</v>") == [("Ana", "Oi gente sim")]

    def test_empty_payload(self):
        assert parse_payload("<v Ana></v>") == []

    def test_special_characters_in_name(self):
        assert parse_payload("<v Márcia D'Ávila - 0173>Olá</v>") == [("Márcia D'Ávila - 0173", "Olá")]


# ── DOCX parser ──────────────────────────────────────────────────
class TestDocxParser:
    def test_extract_paragraphs_br_and_tab(self, tmp_path):
        path = make_docx(str(tmp_path / "x.docx"), ["a\nb", "c\td"])
        assert docx_parser.extract_paragraphs(path) == ["a\nb", "c\td"]

    def test_classic_fixture(self):
        r = docx_parser.parse_docx_file(DOCX_CLASSIC)
        assert r.layout == "docx-classic"
        assert len(r.segments) == len(CLASSIC_PARAGRAPHS)
        s = r.segments[2]
        assert s.speaker == "Márcia D'Ávila"
        assert s.text == "O servidor de testes já está configurado."
        assert s.start == pytest.approx(6.52) and s.end == pytest.approx(9.46)
        assert not s.end_estimated

    def test_modern_fixture(self):
        r = docx_parser.parse_docx_file(DOCX_MODERN)
        assert r.layout == "docx-modern"
        assert r.meeting["title"] == "Revisão do cronograma - portal de inscrições"
        assert r.meeting["date_text"] == "3 de outubro de 2026, 14:00"
        assert r.meeting["duration_seconds"] == 750
        assert r.dropped_notices == 2
        assert [s.speaker for s in r.segments] == [
            "Ana Beatriz Conceição", "Márcia D'Ávila", "Luís Gonçalves", "Ana Beatriz Conceição"]
        assert r.segments[1].text == ("O servidor de e-mail de testes já está configurado. "
                                      "Falta só validar o modelo da mensagem.")
        assert r.segments[0].start == 3 and r.segments[0].end == 15
        assert r.segments[-1].end == 750
        assert all(s.end_estimated for s in r.segments)

    def test_modern_backwards_time_is_text(self, tmp_path):
        path = make_docx(str(tmp_path / "x.docx"), [
            "Ana   1:00", "Começamos.", "Beto   2:00", "Ele disse  0:30", "Fim."])
        r = docx_parser.parse_docx_file(path)
        assert len(r.segments) == 2
        assert r.segments[1].text == "Ele disse 0:30 Fim."

    def test_classic_single_line_entry(self, tmp_path):
        path = make_docx(str(tmp_path / "x.docx"), ["0:0:1.0 --> 0:0:2.0\nsó texto"])
        r = docx_parser.parse_docx_file(path)
        assert r.segments[0].speaker is None
        assert any("uma só linha" in w for w in r.warnings)

    def test_not_a_zip(self, tmp_path):
        with pytest.raises(TranscriptError, match="corrompido"):
            docx_parser.parse_docx_file(write(tmp_path, "x.docx", "isto não é zip"))

    def test_zip_without_document(self, tmp_path):
        path = str(tmp_path / "x.docx")
        with zipfile.ZipFile(path, "w") as zf:
            zf.writestr("foo.txt", "x")
        with pytest.raises(TranscriptError, match="document.xml"):
            docx_parser.parse_docx_file(path)

    def test_empty_document(self, tmp_path):
        with pytest.raises(TranscriptError, match="vazio"):
            docx_parser.parse_docx_file(make_docx(str(tmp_path / "x.docx"), []))

    def test_unrecognized_document(self, tmp_path):
        path = make_docx(str(tmp_path / "x.docx"), ["Relatório", "Texto comum sem horários."])
        with pytest.raises(TranscriptError, match="formato de transcrição"):
            docx_parser.parse_docx_file(path)


# ── normalizer ───────────────────────────────────────────────────
class TestNormalizer:
    def test_display_name(self):
        assert normalizer.display_name("Ana Lima - 1234") == "Ana Lima"
        assert normalizer.display_name("Ana Lima-Souza") == "Ana Lima-Souza"
        assert normalizer.display_name("Equipe 2") == "Equipe 2"
        assert normalizer.display_name(None) is None

    def test_same_utterance_joined_despite_long_pause(self):
        blocks = normalizer.group_segments([seg(0, 1, "A", "um", "g/1"), seg(30, 31, "A", "dois", "g/1")])
        assert len(blocks) == 1 and blocks[0]["text"] == "um dois"

    def test_pause_limit(self):
        segs = [seg(0, 1, "A", key="g/1"), seg(3, 4, "A", key="g/2")]
        assert len(normalizer.group_segments(segs, max_gap=5)) == 1
        assert len(normalizer.group_segments(segs, max_gap=1.5)) == 2

    def test_negative_gap_rejected(self):
        with pytest.raises(TranscriptError):
            normalizer.group_segments([seg(0, 1, "A")], max_gap=-1)

    def test_speaker_change_splits(self):
        blocks = normalizer.group_segments([seg(0, 1, "A"), seg(1, 2, "B"), seg(2, 3, "A")])
        assert [b["speaker"] for b in blocks] == ["A", "B", "A"]

    def test_interjection_inside_utterance(self):
        segs = [seg(0, 3, "A", "começo", "g/1"), seg(2, 2.5, "B", "sim", "g/2"), seg(3, 6, "A", "fim", "g/1")]
        blocks = normalizer.group_segments(segs)
        assert [(b["speaker"], b["text"]) for b in blocks] == [("A", "começo fim"), ("B", "sim")]

    def test_unknown_speakers_grouped(self):
        blocks = normalizer.group_segments([seg(0, 1, None), seg(1.5, 2, None)])
        assert len(blocks) == 1 and blocks[0]["display_name"] is None

    def test_sort_out_of_order(self):
        segs, n = normalizer.sort_segments([seg(5, 6, "A"), seg(1, 2, "B"), seg(3, 4, "C")])
        assert n == 1 and [s.speaker for s in segs] == ["B", "C", "A"]

    def test_talk_time_no_double_count(self):
        segs = [seg(0, 4, "A", key="g/1"), seg(2, 6, "A", key="g/1")]
        stats = normalizer.speaker_stats(segs, normalizer.group_segments(segs))
        assert stats[0]["talk_seconds"] == 6

    def test_language(self):
        pt = normalizer.detect_language(["Então, isso não é para agora, mas a gente vai ver com o time "
                                         "porque está muito em cima e eu já falei que também não dá"])
        assert pt["code"] == "pt"
        assert normalizer.detect_language(["ok"])["code"] is None

    def test_normalize_fixture(self):
        doc = normalizer.normalize(parse_vtt_file(VTT), {"kind": "file"})
        assert doc["schema"] == SCHEMA
        st = doc["stats"]
        assert st["segment_count"] == 14 and st["block_count"] == 9 and st["speaker_count"] == 4
        assert st["start"] == pytest.approx(312.48) and st["end"] == pytest.approx(379.6)
        assert st["overlapping_segments"] == 2
        assert doc["source"]["layout"] == "teams-vtt"
        names = {s["display_name"] for s in doc["speakers"]}
        assert names == {"Ana Beatriz Conceição", "João Pedro Araújo", "Márcia D'Ávila", "Luís Gonçalves"}
        joao = doc["blocks"][1]
        assert joao["display_name"] == "João Pedro Araújo"
        assert joao["text"].endswith("e a tela de pagamento.")
        assert doc["language"]["code"] == "pt"

    def test_normalize_max_gap_zero(self):
        doc = normalizer.normalize(parse_vtt_file(VTT), {"kind": "file"}, max_gap=0)
        assert doc["stats"]["block_count"] == 10

    def test_normalize_reorders_with_warning(self):
        segs = [seg(5, 6, "A"), seg(1, 2, "B")]
        doc = normalizer.normalize(ParseResult(segs, "vtt", "webvtt"), {})
        assert [b["speaker"] for b in doc["blocks"]] == ["B", "A"]
        assert any("fora de ordem" in w for w in doc["warnings"])

    def test_regroup(self):
        doc = normalizer.normalize(parse_vtt_file(VTT), {"kind": "file"})
        assert normalizer.regroup(doc, 0)["stats"]["block_count"] == 10


# ── transcript / session ─────────────────────────────────────────
class TestTranscript:
    def test_import_save_load(self, tmp_path):
        doc = transcript.import_file(VTT)
        assert doc["source"]["file_name"] == "reuniao_sintetica.vtt"
        assert len(doc["source"]["sha256"]) == 64
        assert doc["meeting"]["title_from"] == "file_name"
        path = transcript.save_document(doc, str(tmp_path / "out" / "t.json"))
        loaded = transcript.load_document(path)
        assert loaded["stats"] == doc["stats"]
        assert "Conceição" in open(path, encoding="utf-8").read()  # not \\u-escaped

    def test_unsupported_extension(self, tmp_path):
        with pytest.raises(TranscriptError, match="extensão"):
            transcript.import_file(write(tmp_path, "a.srt", "1\n"))

    def test_missing_file(self):
        with pytest.raises(TranscriptError, match="não encontrado"):
            transcript.import_file("/nao/existe.vtt")

    def test_empty_docx_file(self, tmp_path):
        with pytest.raises(TranscriptError, match="vazio"):
            transcript.import_file(write(tmp_path, "a.docx", b""))

    def test_load_wrong_schema(self, tmp_path):
        with pytest.raises(TranscriptError, match="normalizada"):
            transcript.load_document(write(tmp_path, "x.json", json.dumps({"a": 1})))

    def test_load_invalid_json(self, tmp_path):
        with pytest.raises(TranscriptError, match="JSON"):
            transcript.load_document(write(tmp_path, "x.json", "{"))

    def test_load_any_regroups(self, tmp_path):
        path = transcript.save_document(transcript.import_file(VTT), str(tmp_path / "t.json"))
        assert len(transcript.load_any(path, max_gap=0)["blocks"]) == 10
        assert len(transcript.load_any(VTT)["blocks"]) == 9

    def test_info_and_speakers(self):
        doc = transcript.import_file(DOCX_MODERN)
        info = transcript.info(doc)
        assert info["title"] == "Revisão do cronograma - portal de inscrições"
        assert info["speaker_count"] == 3
        assert info["source"]["layout"] == "docx-modern"
        sp = transcript.speakers(doc)
        assert sp[0]["utterances"] >= 1 and "talk_seconds" in sp[0]


class TestSession:
    def test_state_dir_env(self, tmp_path):
        assert session.state_dir() == str(tmp_path / "state")

    def test_current_roundtrip(self, tmp_path):
        assert session.get_current() is None
        session.set_current(str(tmp_path / "t.json"))
        assert session.get_current() == str(tmp_path / "t.json")

    def test_default_output_path(self):
        p = session.default_output_path("/x/[Cliente] - Reunião de teste.vtt")
        assert p.endswith(os.path.join("transcripts", "Cliente_-_Reunião_de_teste.json"))


# ── export ───────────────────────────────────────────────────────
class TestExport:
    @pytest.fixture
    def doc(self):
        return transcript.import_file(VTT)

    def test_markdown(self, doc):
        md = export.render(doc, "md")
        assert md.startswith("# Transcrição: reuniao_sintetica")
        assert "Participantes que falaram (4):" in md
        assert "00:05:12 a 00:06:19" in md
        assert "[00:05:12] Ana Beatriz Conceição: Bom dia, pessoal." in md
        assert " - 4821" not in md

    def test_markdown_without_timestamps(self, doc):
        md = export.render(doc, "md", timestamps=False)
        assert "\nAna Beatriz Conceição: Bom dia" in md
        assert "[00:05:12]" not in md

    def test_full_names(self, doc):
        assert "Ana Beatriz Conceição - 4821: Bom dia" in export.render(doc, "txt", full_names=True)

    def test_text(self, doc):
        txt = export.render(doc, "txt")
        lines = txt.splitlines()
        assert lines[0] == "Reunião: reuniao_sintetica"
        assert sum(1 for ln in lines if ln.startswith("[")) == 9

    def test_json(self, doc):
        data = json.loads(export.render(doc, "json"))
        assert data["start"] == "00:05:12"
        assert len(data["utterances"]) == 9
        assert data["utterances"][0]["speaker"] == "Ana Beatriz Conceição"
        assert data["source"]["format"] == "vtt"
        nots = json.loads(export.render(doc, "json", timestamps=False))
        assert "start" not in nots["utterances"][0]

    def test_unknown_format(self, doc):
        with pytest.raises(ValueError, match="formato"):
            export.render(doc, "pdf")

    def test_unknown_speaker_label(self):
        doc = normalizer.normalize(
            ParseResult([seg(0, 1, None, "Oi")], "vtt", "webvtt"), {"kind": "file"})
        assert "(falante não identificado): Oi" in export.render(doc, "md")

    def test_estimated_note_for_modern_docx(self):
        md = export.render(transcript.import_file(DOCX_MODERN), "md")
        assert "não traz horário de fim" in md
        assert "Data informada no arquivo: 3 de outubro de 2026, 14:00" in md
