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
    if name == "sea-teams":  # alias of cli-anything-teams (same entry point)
        name = "cli-anything-teams"
    module = name.replace("cli-anything-", "cli_anything.") + "." + name.split("-")[-1] + "_cli"
    print(f"[_resolve_cli] Falling back to: {sys.executable} -m {module}")
    return [sys.executable, "-m", module]


class _CLIHarness:
    """Isolated HOME/state and helpers to run the installed command."""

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


class TestCLISubprocess(_CLIHarness):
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


# ── Library: batch import, list, search ──────────────────────────
from datetime import datetime  # noqa: E402

from cli_anything.teams.tests.fixtures.build_fixtures import (  # noqa: E402
    LIBRARY_MEETINGS, build_simple_vtt, write_library_fixtures,
)

KICKOFF = "[Acme_RJ] - Portal do Aluno - Kickoff.vtt"
REVISAO = "[ACME_RJ]- Portal do Aluno - Revisão de requisitos.vtt"
FROTA = "[Lumen] - App de Frota - Homologação final .vtt"
SOLTA = "reuniao_solta.vtt"
MTIMES = {KICKOFF: "2026-03-02T10:00:00", REVISAO: "2026-03-16T15:30:00",
          FROTA: "2026-04-01T09:00:00", SOLTA: "2026-02-20T08:00:00"}


class TestLibraryCLI(_CLIHarness):

    @pytest.fixture(autouse=True)
    def _raw(self, _env):
        self.downloads = str(self.tmp / "downloads")
        self.raw = write_library_fixtures(self.downloads)
        for name, iso in MTIMES.items():
            ts = datetime.fromisoformat(iso).timestamp()
            os.utime(self.raw[name], (ts, ts))

    def _import_all(self):
        return self._json(["transcript", "import", self.downloads])

    # ── batch import ──
    def test_import_folder_and_reimport(self):
        data = self._import_all()
        assert data["summary"] == {"imported": 4, "updated": 0, "kept": 0, "failed": 0}
        assert data["current_changed"] is False
        assert all(r["date"]["estimated"] for r in data["results"])
        again = self._json(["transcript", "import", self.downloads])
        assert again["summary"]["kept"] == 4
        assert len(os.listdir(os.path.join(self.env["CLI_ANYTHING_TEAMS_HOME"], "transcripts"))) == 4
        cur = self._json(["transcript", "current"])
        assert cur["current_transcript"] is None
        human = self._run(["transcript", "import", self.downloads]).stdout
        assert "mantido" in human and "0 importado(s), 0 atualizado(s), 4 mantido(s), 0 com erro" in human

    def test_import_several_files_with_one_bad(self):
        bad = self.tmp / "ruim.vtt"
        bad.write_bytes(b"")
        r = self._run(["--json", "transcript", "import", self.raw[KICKOFF], str(bad), self.raw[FROTA]],
                      check=False)
        assert r.returncode == 1
        data = json.loads(r.stdout)
        assert data["summary"]["imported"] == 2 and data["summary"]["failed"] == 1
        assert "vazio" in next(x for x in data["results"] if x["status"] == "failed")["error"]

    def test_import_single_status_and_date(self):
        first = self._json(["transcript", "import", self.raw[KICKOFF]])
        assert first["status"] == "imported" and first["current"] is True
        assert first["date"]["value"] == "2026-03-02" and first["date"]["estimated"] is True
        assert first["catalog"]["client"] == "Acme_RJ"
        kept = self._run(["transcript", "import", self.raw[KICKOFF]]).stdout
        assert "mantida (sem mudança)" in kept and "estimada" in kept
        upd = self._json(["transcript", "import", self.raw[KICKOFF], "--date", "2026-02-27"])
        assert upd["status"] == "updated"
        assert upd["date"] == {"value": "2026-02-27", "datetime": None, "source": "manual",
                               "estimated": False}
        r = self._run(["--json", "transcript", "import", self.raw[KICKOFF], "--date", "27/02/2026"],
                      check=False)
        assert r.returncode == 1 and "AAAA-MM-DD" in json.loads(r.stdout)["error"]

    def test_output_option_rejected_in_batch(self):
        r = self._run(["transcript", "import", self.downloads, "-o", str(self.tmp / "x.json")], check=False)
        assert r.returncode == 1 and "único arquivo" in r.stderr

    # ── list ──
    def test_list_json_and_filters(self):
        self._import_all()
        data = self._json(["transcript", "list"])
        assert data["count"] == 4
        assert [e["date"]["value"] for e in data["transcripts"]][0] == "2026-04-01"
        assert self._json(["transcript", "list", "--client", "acme rj"])["count"] == 2
        assert self._json(["transcript", "list", "--project", "frota"])["count"] == 1
        assert self._json(["transcript", "list", "--meeting", "revisao"])["count"] == 1
        assert self._json(["transcript", "list", "--speaker", "otavio"])["count"] == 1
        assert self._json(["transcript", "list", "--since", "2026-03-01", "--until", "2026-03-31"])["count"] == 2
        r = self._run(["--json", "transcript", "list", "--since", "2026-04-01", "--until", "2026-03-01"],
                      check=False)
        assert r.returncode == 1

    def test_list_human_table(self):
        self._import_all()
        out = self._run(["transcript", "list"]).stdout
        lines = out.splitlines()
        assert lines[0].split() == ["Data", "Cliente", "Projeto", "Assunto", "/", "título",
                                    "Duração", "Falas", "Falantes"]
        assert lines[2].startswith("~2026-04-01  Lumen")
        assert "~ data estimada" in out and "4 de 4 transcrição(ões)." in out
        long_out = self._run(["transcript", "list", "-l", "--client", "lumen"]).stdout
        assert "falantes (2): Otávio Lins, Helena Prado" in long_out
        assert "id: Lumen_-_App_de_Frota_-_Homologação_final" in long_out

    def test_list_empty(self):
        out = self._run(["transcript", "list"]).stdout
        assert "Nenhuma transcrição importada" in out

    def test_export_by_id(self):
        self._import_all()
        entry = self._json(["transcript", "list", "--client", "lumen"])["transcripts"][0]
        md = self._run(["transcript", "export", entry["id"], "-f", "md"]).stdout
        assert "Otávio Lins: Começamos a homologação final" in md

    # ── search ──
    def test_search_json(self):
        self._import_all()
        data = self._json(["transcript", "search", "homologacao"])
        assert data["total_hits"] == 4 and data["meeting_count"] == 3
        hit = data["results"][0]["hits"][0]
        assert {"time", "display_name", "text", "matches"} <= set(hit)
        assert data["results"][0]["meeting"]["client"] == "Lumen"
        assert self._json(["transcript", "search", "HOMOLOGAÇÃO", "--client", "acme"])["total_hits"] == 2
        assert self._json(["transcript", "search", r"homolog\w+ final", "--regex"])["total_hits"] == 1
        data = self._json(["transcript", "search", "ambiente de testes", "--context", "1"])
        hit = data["results"][0]["hits"][0]
        assert len(hit["context_before"]) == 1 and len(hit["context_after"]) == 1
        assert self._json(["transcript", "search", "homologação", "--limit", "1"])["truncated"] is True

    def test_search_human(self):
        self._import_all()
        out = self._run(["transcript", "search", "ambiente de testes", "-C", "1"]).stdout
        assert "1 fala(s) com 'ambiente de testes'" in out
        assert "[Acme_RJ] Portal do Aluno — Kickoff  ·  ~2026-03-02" in out
        assert "▸ 00:01:20  Caio Nunes: Preciso do ambiente de testes antes disso." in out
        assert "00:01:00  Rita Moreira:" in out and "00:01:25  Helena Prado:" in out
        none = self._run(["transcript", "search", "inexistente"])
        assert none.returncode == 0 and "Nenhum resultado" in none.stdout
        bad = self._run(["transcript", "search", "(x", "--regex"], check=False)
        assert bad.returncode == 1 and "expressão regular inválida" in bad.stderr

    def test_v1_transcript_listed_and_searched(self):
        doc = json.loads(self._run(["transcript", "import", self.raw[FROTA], "-o", "-"]).stdout)
        doc["schema_version"] = 1
        for key in ("date", "catalog"):
            doc["meeting"].pop(key)
        doc["source"].pop("mtime")
        lib_dir = os.path.join(self.env["CLI_ANYTHING_TEAMS_HOME"], "transcripts")
        os.makedirs(lib_dir)
        with open(os.path.join(lib_dir, "antiga_v1.json"), "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False)
        entry = self._json(["transcript", "list"])["transcripts"][0]
        assert entry["stored_schema_version"] == 1 and entry["client"] == "Lumen"
        assert entry["date"]["value"] == "2026-04-01" and entry["date"]["estimated"]
        assert self._json(["transcript", "search", "homologação"])["total_hits"] == 2
        upd = self._json(["transcript", "import", self.raw[FROTA]])
        assert upd["status"] == "updated" and "v2" in upd["reason"]

    def test_nfd_and_nfc_names_align_and_share_id(self):
        import unicodedata
        name = "[Ótica_SP] - Previsão de Orçamentos - Alinhamento.vtt"
        nfd_dir = self.tmp / "nfd"
        nfd_dir.mkdir()
        nfd_path = nfd_dir / unicodedata.normalize("NFD", name)
        nfd_path.write_text(build_simple_vtt(LIBRARY_MEETINGS[SOLTA][:1]), encoding="utf-8", newline="")
        first = self._json(["transcript", "import", str(nfd_path)])
        assert first["id"] == "Ótica_SP_-_Previsão_de_Orçamentos_-_Alinhamento"
        nfc_path = str(nfd_dir / unicodedata.normalize("NFC", name))
        again = self._json(["transcript", "import", nfc_path])
        assert again["status"] == "kept" and again["id"] == first["id"]
        self._import_all()
        out = self._run(["transcript", "list"]).stdout.splitlines()
        header = out[0]
        col = header.index("Duração")
        rows = [ln for ln in out[2:] if ln.startswith("~2")]
        assert len(rows) == 5
        for ln in rows:
            visible = unicodedata.normalize("NFC", ln)
            assert visible[col:col + 8].strip().count(":") == 2, ln
        md = self._run(["transcript", "export", unicodedata.normalize("NFD", first["id"]), "-f", "txt"])
        assert md.returncode == 0

    def test_repl_list_and_search(self):
        self._import_all()
        r = self._run([], stdin="transcript list --client lumen\ntranscript search frota\nquit\n")
        assert r.returncode == 0
        assert "Lumen" in r.stdout and "fala(s) com 'frota'" in r.stdout


# ── Stage 2 reconnaissance: auth / meeting probe ─────────────────
import stat  # noqa: E402

from cli_anything.teams.tests.fixtures.synthetic_pages import FORBIDDEN, SyntheticServer  # noqa: E402


def _has_browser():
    import importlib.util
    if importlib.util.find_spec("playwright") is None:
        return False
    return os.path.isdir("/Applications/Google Chrome.app") or sys.platform != "darwin"


class TestStage2CLI(_CLIHarness):
    def test_help(self):
        out = self._run(["--help"]).stdout
        assert "auth" in out and "meeting" in out
        assert all(c in self._run(["auth", "--help"]).stdout for c in ("login", "status", "logout"))
        mt = self._run(["meeting", "--help"]).stdout
        cmds = [ln.split()[0] for ln in mt.split("Commands:")[-1].splitlines() if ln.strip()]
        assert {"probe", "list", "fetch"} <= set(cmds)
        fh = self._run(["meeting", "fetch", "--help"]).stdout
        for opt in ("--title", "--date", "--time", "--since", "--until", "--allow-partial", "--timeout", "--visible"):
            assert opt in fh

    def test_fetch_argument_errors(self):
        r = self._run(["--json", "meeting", "fetch", "--title", "kickoff"], check=False)
        assert r.returncode == 1 and "--date" in json.loads(r.stdout)["error"]
        r = self._run(["--json", "meeting", "fetch", "--title", "kickoff", "--date", "27/11/2026"], check=False)
        assert r.returncode == 1 and "AAAA-MM-DD" in json.loads(r.stdout)["error"]

    def test_status_and_logout_without_profile(self):
        st = self._json(["auth", "status"])
        assert st["state"] == "no_profile" and st["profile"].startswith(self.env["CLI_ANYTHING_TEAMS_HOME"])
        assert "sem perfil" in self._run(["auth", "status"]).stdout
        assert self._json(["auth", "logout"])["removed"] is False
        assert "Nenhum perfil" in self._run(["auth", "logout"]).stdout

    def test_missing_extra(self):
        env = dict(self.env, CLI_ANYTHING_TEAMS_DISABLE_BROWSER="1")
        r = subprocess.run(self.CLI_BASE + ["meeting", "probe", "https://teams.microsoft.com/l/x"],
                           capture_output=True, text=True, env=env)
        assert r.returncode == 2 and 'pip install "cli-anything-teams[browser]"' in r.stderr
        r = subprocess.run(self.CLI_BASE + ["--json", "auth", "login"], capture_output=True, text=True, env=env)
        assert r.returncode == 2 and "[browser]" in json.loads(r.stdout)["error"]
        r = subprocess.run(self.CLI_BASE + ["meeting", "fetch", "--title", "x" * 5, "--date", "2026-11-10"],
                           capture_output=True, text=True, env=env)
        assert r.returncode == 2 and "[browser]" in r.stderr

    def test_state_permissions(self):
        self._run(["transcript", "import", VTT])
        home = self.env["CLI_ANYTHING_TEAMS_HOME"]
        assert stat.S_IMODE(os.stat(home).st_mode) == 0o700
        tdir = os.path.join(home, "transcripts")
        assert stat.S_IMODE(os.stat(tdir).st_mode) == 0o700
        for name in os.listdir(tdir):
            assert stat.S_IMODE(os.stat(os.path.join(tdir, name)).st_mode) == 0o600
        os.chmod(home, 0o755)
        self._run(["transcript", "list"])
        assert stat.S_IMODE(os.stat(home).st_mode) == 0o700

    @pytest.mark.skipif(not _has_browser(), reason="Playwright ou Google Chrome ausente")
    def test_probe_synthetic_page(self):
        with SyntheticServer() as srv:
            data = self._json(["meeting", "probe", srv.url("/recap.html"), "--headless", "--wait", "1.5"])
            assert srv.danger_clicks == 0
        path = data["report_path"]
        assert path.startswith(os.path.join(self.env["CLI_ANYTHING_TEAMS_HOME"], "probe"))
        assert data["summary"]["media_transcripts_hypothesis"]["seen"] is True
        text = open(path, encoding="utf-8").read().lower()
        assert not [f for f in FORBIDDEN if f.lower() in text]
        print(f"\n  Relatório da sonda (sintético): {os.path.getsize(path):,} bytes")


# ── Alias: sea-teams is the same program as cli-anything-teams ──
class TestSeaTeamsAlias(_CLIHarness):
    ALIAS = _resolve_cli("sea-teams")

    def _both(self, args):
        a = subprocess.run(self.CLI_BASE + args, capture_output=True, text=True, encoding="utf-8", env=self.env)
        b = subprocess.run(self.ALIAS + args, capture_output=True, text=True, encoding="utf-8", env=self.env)
        return a, b

    def test_help_and_version_show_invoked_name(self):
        if len(self.ALIAS) != 1:
            pytest.skip("alias not installed (python -m fallback has no program name)")
        a, b = self._both(["--help"])
        assert a.stdout.startswith("Usage: cli-anything-teams ")
        assert b.stdout.startswith("Usage: sea-teams ")
        assert a.stdout.split("\n", 1)[1] == b.stdout.split("\n", 1)[1]   # same body
        a, b = self._both(["--version"])
        assert a.stdout.strip() == "cli-anything-teams, version 0.1.0"
        assert b.stdout.strip() == "sea-teams, version 0.1.0"
        a, b = self._both(["meeting", "fetch", "--help"])
        assert b.stdout.startswith("Usage: sea-teams meeting fetch")

    def test_same_json_result(self):
        a, b = self._both(["--json", "transcript", "info", VTT])
        assert a.returncode == b.returncode == 0
        assert json.loads(a.stdout) == json.loads(b.stdout)

    def test_same_state_folder(self):
        imported = json.loads(subprocess.run(self.ALIAS + ["--json", "transcript", "import", VTT],
                                             capture_output=True, text=True, env=self.env).stdout)
        a, b = self._both(["--json", "transcript", "list"])
        la, lb = json.loads(a.stdout), json.loads(b.stdout)
        assert la == lb and la["count"] == 1
        assert la["transcripts"][0]["id"] == imported["id"]
        assert la["library"].startswith(self.env["CLI_ANYTHING_TEAMS_HOME"])
        a, b = self._both(["--json", "auth", "status"])
        assert json.loads(a.stdout) == json.loads(b.stdout)

    def test_errors_identical(self):
        a, b = self._both(["--json", "transcript", "info", str(self.tmp / "nao-existe.vtt")])
        assert a.returncode == b.returncode == 1
        assert json.loads(a.stdout) == json.loads(b.stdout)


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
