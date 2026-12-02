"""End-to-end tests: run the installed ``cli-anything-teams`` command on transcript files.

There is no backend software to invoke: the "real software" is Teams, which
produced the files. The fixtures are synthetic files in the format Teams
exports (see TEST.md). An optional test runs on a real export whose path comes
from ``CLI_ANYTHING_TEAMS_REAL_VTT``; it only checks aggregate numbers and never
prints transcript content.

Run with the installed command enforced:
    CLI_ANYTHING_FORCE_INSTALLED=1 python -m pytest cli_anything/teams/tests -v -s
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys

import pytest

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")
VTT = os.path.join(FIXTURES, "reuniao_sintetica.vtt")
DOCX_CLASSIC = os.path.join(FIXTURES, "reuniao_classica.docx")
DOCX_MODERN = os.path.join(FIXTURES, "reuniao_atual.docx")


def _resolve_cli(name):
    """Resolve installed CLI command; falls back to python -m for dev.

    Set env CLI_ANYTHING_FORCE_INSTALLED=1 to require the installed command.
    """
    force = os.environ.get("CLI_ANYTHING_FORCE_INSTALLED", "").strip() == "1"
    path = shutil.which(name)
    if path:
        print(f"[_resolve_cli] Using installed command: {path}")
        return [path]
    if force:
        raise RuntimeError(f"{name} not found in PATH. Install with: pip install -e .")
    module = name.replace("cli-anything-", "cli_anything.") + "." + name.split("-")[-1] + "_cli"
    print(f"[_resolve_cli] Falling back to: {sys.executable} -m {module}")
    return [sys.executable, "-m", module]


class TestCLISubprocess:
    CLI_BASE = _resolve_cli("cli-anything-teams")

    @pytest.fixture(autouse=True)
    def _env(self, tmp_path):
        self.tmp = tmp_path
        self.env = dict(os.environ)
        self.env["HOME"] = str(tmp_path / "home")
        self.env["CLI_ANYTHING_TEAMS_HOME"] = str(tmp_path / "state")
        os.makedirs(self.env["HOME"])

    def _run(self, args, check=True, stdin=None):
        return subprocess.run(
            self.CLI_BASE + args,
            capture_output=True, text=True, encoding="utf-8",
            check=check, env=self.env, input=stdin,
        )

    def _json(self, args):
        result = self._run(["--json"] + args)
        return json.loads(result.stdout)

    # ── help ──
    def test_help(self):
        assert "transcript" in self._run(["--help"]).stdout
        out = self._run(["transcript", "--help"]).stdout
        for cmd in ("import", "export", "speakers", "info"):
            assert cmd in out

    def test_version(self):
        assert "0.1.0" in self._run(["--version"]).stdout

    # ── import ──
    def test_import_vtt_json(self):
        out_path = str(self.tmp / "t.json")
        data = self._json(["transcript", "import", VTT, "-o", out_path])
        assert data["output"] == out_path and data["current"] is True
        assert data["segment_count"] == 14 and data["block_count"] == 9 and data["speaker_count"] == 4
        assert data["source"]["layout"] == "teams-vtt"
        saved = json.load(open(out_path, encoding="utf-8"))
        assert saved["schema"] == "cli-anything-teams/transcript"
        assert saved["source"]["kind"] == "file"
        assert len(saved["segments"]) == 14
        print(f"\n  JSON normalizado: {out_path} ({os.path.getsize(out_path):,} bytes)")

    def test_import_default_location_and_current(self):
        data = self._json(["transcript", "import", VTT])
        assert data["output"].startswith(self.env["CLI_ANYTHING_TEAMS_HOME"])
        cur = self._json(["transcript", "current"])
        assert cur["current_transcript"] == data["output"]

    def test_import_stdout(self):
        doc = json.loads(self._run(["transcript", "import", VTT, "-o", "-"]).stdout)
        assert doc["stats"]["block_count"] == 9
        assert not os.path.exists(os.path.join(self.env["CLI_ANYTHING_TEAMS_HOME"], "session.json"))

    def test_import_docx_classic(self):
        data = self._json(["transcript", "import", DOCX_CLASSIC, "--no-current"])
        assert data["source"]["layout"] == "docx-classic"
        assert data["segment_count"] == 4 and data["speaker_count"] == 3

    def test_import_docx_modern(self):
        data = self._json(["transcript", "import", DOCX_MODERN])
        assert data["source"]["layout"] == "docx-modern"
        assert data["title"] == "Revisão do cronograma - portal de inscrições"
        assert data["meeting"]["duration_seconds"] == 750

    # ── export ──
    def test_export_md_from_current(self):
        self._run(["transcript", "import", VTT])
        md = self._run(["transcript", "export", "--format", "md"]).stdout
        assert md.startswith("# Transcrição: reuniao_sintetica")
        assert "Participantes que falaram (4):" in md
        assert "[00:05:12] Ana Beatriz Conceição: Bom dia, pessoal." in md
        assert md.count("\n[") == 9

    def test_export_md_no_timestamps_to_file(self):
        out = str(self.tmp / "ata.md")
        data = self._json(["transcript", "export", VTT, "-f", "md", "--no-timestamps", "-o", out])
        assert data["output"] == out and data["blocks"] == 9
        text = open(out, encoding="utf-8").read()
        assert "\nAna Beatriz Conceição: Bom dia" in text and "[00:" not in text
        assert data["bytes"] == len(text.encode("utf-8"))
        print(f"\n  Markdown: {out} ({data['bytes']:,} bytes)")

    def test_export_txt(self):
        txt = self._run(["transcript", "export", VTT, "-f", "txt"]).stdout
        assert txt.splitlines()[0] == "Reunião: reuniao_sintetica"

    def test_export_json(self):
        data = json.loads(self._run(["transcript", "export", VTT, "-f", "json"]).stdout)
        assert len(data["utterances"]) == 9 and data["start"] == "00:05:12"

    def test_export_json_wrapper(self):
        data = self._json(["transcript", "export", VTT, "-f", "txt"])
        assert data["format"] == "txt" and "Reunião:" in data["content"]

    def test_export_regroup(self):
        fine = json.loads(self._run(["transcript", "export", VTT, "-f", "json", "--max-gap", "0"]).stdout)
        coarse = json.loads(self._run(["transcript", "export", VTT, "-f", "json", "--max-gap", "30"]).stdout)
        assert len(fine["utterances"]) == 10 and len(coarse["utterances"]) < 9

    def test_export_full_names(self):
        txt = self._run(["transcript", "export", VTT, "-f", "txt", "--full-names"]).stdout
        assert "Ana Beatriz Conceição - 4821:" in txt

    def test_global_transcript_option(self):
        out_path = str(self.tmp / "t.json")
        self._run(["transcript", "import", VTT, "-o", out_path, "--no-current"])
        data = self._json(["--transcript", out_path, "transcript", "info"])
        assert data["block_count"] == 9

    # ── speakers / info ──
    def test_speakers(self):
        data = self._json(["transcript", "speakers", VTT])
        assert {s["display_name"] for s in data} == {
            "Ana Beatriz Conceição", "João Pedro Araújo", "Márcia D'Ávila", "Luís Gonçalves"}
        ana = next(s for s in data if s["display_name"] == "Ana Beatriz Conceição")
        assert ana["name"] == "Ana Beatriz Conceição - 4821"
        assert ana["utterances"] == 3 and ana["talk_seconds"] > 0
        human = self._run(["transcript", "speakers", VTT]).stdout
        assert "Tempo de fala" in human

    def test_info(self):
        data = self._json(["transcript", "info", VTT])
        assert data["start"] == pytest.approx(312.48)
        assert data["times_relative_to"] == "meeting_start"
        assert data["language"]["code"] == "pt"
        assert data["overlapping_segments"] == 2

    # ── errors ──
    def test_error_empty_file(self):
        empty = self.tmp / "vazio.vtt"
        empty.write_bytes(b"")
        r = self._run(["--json", "transcript", "import", str(empty)], check=False)
        assert r.returncode == 1
        assert "vazio" in json.loads(r.stdout)["error"]

    def test_error_unsupported_extension(self):
        f = self.tmp / "a.srt"
        f.write_text("1\n", encoding="utf-8")
        r = self._run(["transcript", "import", str(f)], check=False)
        assert r.returncode == 1 and "extensão não suportada" in r.stderr

    def test_error_vtt_without_cues(self):
        f = self.tmp / "so_cabecalho.vtt"
        f.write_bytes(b"WEBVTT\r\n\r\n")
        r = self._run(["--json", "transcript", "info", str(f)], check=False)
        assert r.returncode == 1 and "nenhuma fala" in json.loads(r.stdout)["error"]

    def test_error_no_current(self):
        r = self._run(["--json", "transcript", "export"], check=False)
        assert r.returncode == 1 and "nenhuma transcrição" in json.loads(r.stdout)["error"]

    # ── REPL ──
    def test_repl_scripted(self):
        r = self._run([], stdin=f"help\ntranscript info {VTT}\nquit\n")
        assert r.returncode == 0
        assert "transcript import" in r.stdout


# ── Optional: real Teams export (content never printed) ──────────
REAL_VTT = os.environ.get("CLI_ANYTHING_TEAMS_REAL_VTT", "").strip()


@pytest.mark.skipif(not REAL_VTT, reason="defina CLI_ANYTHING_TEAMS_REAL_VTT com o caminho de um VTT real")
class TestRealExport:
    CLI_BASE = _resolve_cli("cli-anything-teams")

    def test_real_vtt_aggregates(self, tmp_path):
        env = dict(os.environ, HOME=str(tmp_path), CLI_ANYTHING_TEAMS_HOME=str(tmp_path / "state"))
        r = subprocess.run(self.CLI_BASE + ["transcript", "import", REAL_VTT, "-o", "-"],
                           capture_output=True, text=True, encoding="utf-8", env=env)
        assert r.returncode == 0, "import do VTT real falhou (detalhes omitidos de propósito)"
        doc = json.loads(r.stdout)
        st = doc["stats"]
        segs = doc["segments"]
        placed = sorted(i for b in doc["blocks"] for i in b["segment_indexes"])
        keys = {}
        for b in doc["blocks"]:
            for i in b["segment_indexes"]:
                keys.setdefault(segs[i]["utterance_key"], set()).add(b["index"])
        assert doc["source"]["layout"] == "teams-vtt"
        assert placed == list(range(len(segs)))
        assert all(len(v) == 1 for v in keys.values())
        assert all("</v>" not in s["text"] and "\n" not in s["text"] for s in segs)
        assert all(a["start"] <= b["start"] for a, b in zip(doc["blocks"], doc["blocks"][1:]))
        print(f"\n  VTT real: {st['segment_count']} cues -> {st['block_count']} blocos, "
              f"{st['speaker_count']} falantes, {st['overlapping_segments']} sobreposições, "
              f"{len(doc['warnings'])} avisos")
