"""Stage 2 reconnaissance: permissions, masking, auth state and the probe.

No real Teams session is used. Browser tests run the installed Google Chrome on
SYNTHETIC local pages (tests/fixtures/synthetic_pages.py) with a temporary
profile, and are skipped when Playwright or Chrome is missing.
"""

from __future__ import annotations

import json
import os
import stat

import pytest

from cli_anything.teams.browser import auth, chrome, masking
from cli_anything.teams.core import library, secure_fs, session, transcript
from cli_anything.teams.tests.fixtures.synthetic_pages import (
    API_PATH, CALENDAR_TITLE, DRIVE_ID, FORBIDDEN, ITEM_ID, TOKEN, TRANSCRIPT_ID, USER_SEGMENT,
    SyntheticServer,
)

FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures")
VTT = os.path.join(FIXTURES, "reuniao_sintetica.vtt")


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CLI_ANYTHING_TEAMS_HOME", str(tmp_path / "state"))
    monkeypatch.delenv("CLI_ANYTHING_TEAMS_DISABLE_BROWSER", raising=False)
    os.makedirs(tmp_path / "home")
    session._secured.clear()


def mode(path):
    return stat.S_IMODE(os.stat(path).st_mode)


# ── permissions ──────────────────────────────────────────────────
class TestPermissions:
    def test_new_state_is_private(self):
        res = library.import_into_library(VTT)
        root = session.state_dir()
        assert mode(root) == 0o700
        assert mode(os.path.dirname(res["path"])) == 0o700
        assert mode(res["path"]) == 0o600
        session.set_current(res["path"])
        assert mode(session.session_path()) == 0o600

    def test_existing_state_is_tightened(self, tmp_path):
        root = session.state_dir()
        os.makedirs(os.path.join(root, "transcripts"), mode=0o755)
        os.chmod(root, 0o755)
        os.chmod(os.path.join(root, "transcripts"), 0o755)
        old = os.path.join(root, "transcripts", "velha.json")
        with open(old, "w") as f:
            f.write("{}")
        os.chmod(old, 0o644)
        session.secure_state_dir()
        assert mode(root) == 0o700
        assert mode(os.path.join(root, "transcripts")) == 0o700
        assert mode(old) == 0o600

    def test_chrome_profile_files_left_alone(self):
        root = session.state_dir()
        prof = os.path.join(root, "chrome-profile")
        os.makedirs(prof)
        os.chmod(prof, 0o755)
        f = os.path.join(prof, "Local State")
        open(f, "w").close()
        os.chmod(f, 0o644)
        secure_fs.tighten_tree(root)
        assert mode(prof) == 0o700 and mode(f) == 0o644

    def test_output_outside_state_not_forced(self, tmp_path):
        out = str(tmp_path / "fora" / "t.json")
        transcript.save_document(transcript.import_file(VTT), out)
        assert os.path.isfile(out)
        assert not os.path.exists(session.state_dir())


# ── masking ──────────────────────────────────────────────────────
class TestMasking:
    @pytest.mark.parametrize("host, expected", [
        ("teams.microsoft.com", "teams.microsoft.com"),
        ("login.microsoftonline.com", "login.microsoftonline.com"),
        ("acmesynthetic-my.sharepoint.com", "<tenant>-my.sharepoint.com"),
        ("acmesynthetic.sharepoint.com", "<tenant>.sharepoint.com"),
        ("statics.teams.cdn.office.net", "statics.teams.cdn.office.net"),
        ("example.org", "<other-domain>"),
        ("127.0.0.1", "<local>"),
    ])
    def test_host(self, host, expected):
        assert masking.mask_host(host) == expected

    def test_url_hypothesis_path(self):
        url = "https://acmesynthetic-my.sharepoint.com" + API_PATH + "#frag"
        shape = masking.mask_url(url)
        assert shape.startswith("https://<tenant>-my.sharepoint.com/_api/v2.1/drives/<id:")
        assert "/media/transcripts/<guid>/streamContent?format=<4>&access=<14>" in shape
        assert not masking.find_leaks(shape, [DRIVE_ID, ITEM_ID, TRANSCRIPT_ID, TOKEN, "frag", "acmesynthetic"])
        assert masking.is_transcript_hypothesis(url)
        assert not masking.is_transcript_hypothesis("https://x.sharepoint.com/_api/v2.1/drives/a/items/b")

    def test_url_personal_site_and_numbers(self):
        url = f"https://acme-my.sharepoint.com/personal/{USER_SEGMENT}/Documents/Recordings/123/stream.aspx"
        shape = masking.mask_url(url)
        assert USER_SEGMENT not in shape
        assert shape.endswith("/personal/<id:28>/Documents/Recordings/<num>/stream.aspx")

    def test_url_unknown_segments(self):
        shape = masking.mask_url("https://teams.microsoft.com/l/meetingrecap?threadId=19:abc@thread.v2&x=1")
        assert shape == "https://teams.microsoft.com/l/meetingrecap?threadId=<16>&x=<1>"
        assert masking.mask_url("https://teams.microsoft.com/Planejamento Secreto") \
            .endswith("/<seg:20>")
        assert masking.mask_url("about:blank") == "about:…"

    def test_safe_label(self):
        assert masking.safe_label("Baixar transcrição")["text"] == "baixar transcrição"
        lab = masking.safe_label("Baixar transcrição de Reunião Confidencial Ômega")
        assert "Confidencial" not in lab["text"] and "ômega" not in lab["text"]
        assert lab["masked_words"] == 2
        assert masking.safe_label("Fulana Sintética")["text"] == "…"
        assert masking.safe_label("")["text"] == ""

    @pytest.mark.parametrize("token, kept", [
        ("transcript-list", True), ("fui-Button", True), ("aria-setsize", True),
        ("item-3f2a9c1e-7b4d", False), ("19:abc@thread", False), ("x" * 80, False),
        ("user12345", False),
    ])
    def test_safe_token(self, token, kept):
        assert (masking.safe_token(token) == token) is kept

    def test_find_leaks(self):
        report = {"a": ["ok", {"b": "tem Fulana aqui"}]}
        assert masking.find_leaks(report, ["fulana", "beltrano"]) == ["fulana"]

    def test_transcript_request_hint(self):
        assert masking.looks_like_transcript_request("https://h/x/streamContent", None)
        assert masking.looks_like_transcript_request("https://h/x/blob", "text/vtt")
        assert not masking.looks_like_transcript_request("https://h/x/app.js", "text/javascript")


# ── auth without a browser ───────────────────────────────────────
class TestAuthOffline:
    def test_profile_path_is_inside_state(self):
        assert chrome.profile_dir() == os.path.join(session.state_dir(), "chrome-profile")

    def test_status_no_profile(self):
        st = auth.status()
        assert st["state"] == "no_profile" and not st["profile_exists"]

    def test_status_profile_without_login(self):
        os.makedirs(chrome.profile_dir())
        assert auth.status()["state"] == "unknown"

    def test_classify(self):
        assert auth.classify("https://login.microsoftonline.com/x", {}) == "signed_out"
        assert auth.classify("https://teams.microsoft.com/", {"login_form": True}) == "signed_out"
        assert auth.classify("https://teams.microsoft.com/", {"msal_accounts": 1}) == "signed_in"
        assert auth.classify("https://teams.microsoft.com/", {"msal_id_tokens": 2}) == "signed_in"
        assert auth.classify("https://teams.microsoft.com/", {"msal_accounts": 0}) == "pending"
        assert auth.classify("https://login.microsoftonline.com/x", {"msal_accounts": 1}) == "signed_out"

    def test_logout_to_trash(self):
        prof = chrome.profile_dir()
        os.makedirs(os.path.join(prof, "Default"))
        open(os.path.join(prof, "Default", "Cookies"), "w").close()
        auth.save_record({"last_login_detected_at": "x"})
        assert mode(auth.auth_file()) == 0o600
        res = auth.logout()
        assert res["removed"] and res["method"] == "trash"
        assert res["moved_to"].startswith(os.path.join(os.environ["HOME"], ".Trash"))
        assert not os.path.exists(prof) and not os.path.exists(auth.auth_file())
        assert auth.logout()["removed"] is False

    def test_logout_delete_per_file(self):
        prof = chrome.profile_dir()
        os.makedirs(os.path.join(prof, "Default", "Cache"))
        for name in ("a", "b"):
            open(os.path.join(prof, "Default", "Cache", name), "w").close()
        os.symlink("nowhere", os.path.join(prof, "link"))
        res = auth.logout(delete=True)
        assert res["method"] == "deleted" and res["files_removed"] == 3  # 2 files + 1 link
        assert not os.path.lexists(prof)

    def test_logout_refuses_open_profile(self):
        prof = chrome.profile_dir()
        os.makedirs(prof)
        os.symlink("host-123", os.path.join(prof, "SingletonLock"))
        with pytest.raises(chrome.BrowserError, match="em uso"):
            auth.logout()

    def test_missing_extra_message(self, monkeypatch):
        monkeypatch.setenv("CLI_ANYTHING_TEAMS_DISABLE_BROWSER", "1")
        with pytest.raises(chrome.BrowserError, match=r'cli-anything-teams\[browser\]'):
            chrome.require_playwright()


# ── with the installed Chrome ────────────────────────────────────
def _browser_available() -> bool:
    import importlib.util
    if importlib.util.find_spec("playwright") is None:
        return False
    return os.path.isdir(chrome.CHROME_APP_MAC) or os.name != "posix"


needs_chrome = pytest.mark.skipif(not _browser_available(),
                                  reason="Playwright ou Google Chrome ausente")


@needs_chrome
class TestWithChrome:
    def test_profile_opens_private_and_closes(self):
        with chrome.open_context(headless=True) as ctx:
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page.set_content("<p>ok</p>")
            assert chrome.profile_in_use()
        assert mode(chrome.profile_dir()) == 0o700
        assert not chrome.profile_in_use()

    def test_status_check_signed_out_and_in(self, monkeypatch):
        with SyntheticServer() as srv:
            monkeypatch.setenv("CLI_ANYTHING_TEAMS_START_URL", srv.url("/redirect"))
            st = auth.status(check=True, timeout=15)
            assert st["state"] == "signed_out" and st["checked_now"]
            assert st["final_url_shape"] == "http://<local>/login.html"
            # a non-Teams host is never "signed in", whatever its storage says
            monkeypatch.setenv("CLI_ANYTHING_TEAMS_START_URL", srv.url("/signin.html"))
            monkeypatch.setattr(auth, "MIN_SETTLE", 0)
            monkeypatch.setattr(auth, "POLL_SECONDS", 0.5)
            assert auth.status(check=True, timeout=4)["state"] == "indeterminate"
            monkeypatch.setenv("CLI_ANYTHING_TEAMS_TEST_HOSTS", "127.0.0.1")
            assert auth.status(check=True, timeout=15)["state"] == "signed_in"
        assert auth.status()["state"] == "signed_in"   # recorded, no browser

    def test_probe_recap_page(self):
        from cli_anything.teams.browser import probe
        with SyntheticServer() as srv:
            report = probe.run_probe(srv.url("/recap.html"), wait=1.5, headless=True)
            danger = srv.danger_clicks
        assert danger == 0                                   # only the transcript tab was clicked
        assert report["transcript_tab"]["clicked"] is True
        s = report["summary"]
        assert s["download_control"]["present"] and s["download_control"]["enabled"]
        assert s["download_control"]["other_download_controls"] == 0
        panel = s["transcript_panel"]
        assert panel["utterances_loaded"] == 5 and panel["declared_total"] == 40
        assert panel["virtualized"] is True
        assert panel["container"]["data_tid"] == "transcript-list"
        assert set(panel["leaf_kinds"]) == {"name_like", "time", "text"}
        assert all(s["metadata_available"].values())
        hyp = s["media_transcripts_hypothesis"]
        assert hyp == {"seen": True, "count": 1, "webvtt_bodies": 1}
        cand = [c for c in report["network"]["transcript_candidates"]
                if c["matches_media_transcripts_hypothesis"]][0]
        assert cand["content_type"] == "text/vtt" and cand["body_size"] > 0
        # privacy
        assert masking.find_leaks(report, FORBIDDEN) == []
        path = report["report_path"]
        assert path.startswith(os.path.join(session.state_dir(), "probe"))
        assert mode(path) == 0o600 and mode(os.path.dirname(path)) == 0o700
        on_disk = json.load(open(path, encoding="utf-8"))
        assert masking.find_leaks(on_disk, FORBIDDEN) == []

    def test_probe_empty_page_and_login_redirect(self, tmp_path):
        from cli_anything.teams.browser import probe
        with SyntheticServer() as srv:
            empty = probe.run_probe(srv.url("/empty.html"), wait=0.5, headless=True,
                                    output=str(tmp_path / "e.json"))
            login = probe.run_probe(srv.url("/redirect"), wait=0.5, headless=True,
                                    output=str(tmp_path / "l.json"))
            assert srv.danger_clicks == 0
        assert empty["summary"]["transcript_panel"] is None
        assert not empty["summary"]["download_control"]["present"]
        assert not empty["transcript_tab"]["found"]
        assert login["session"] == "signed_out"
        assert login["navigation"]["final_url_shape"] == "http://<local>/login.html"
        for rep in (empty, login):
            assert masking.find_leaks(rep, FORBIDDEN) == []

    def test_probe_goes_through_launcher_page(self, tmp_path):
        from cli_anything.teams.browser import probe
        with SyntheticServer() as srv:
            rep = probe.run_probe(srv.url("/dl/launcher/launcher.html?url=x"), wait=1.0, headless=True,
                                  output=str(tmp_path / "x.json"))
            assert srv.danger_clicks == 0           # neither "download the app" nor "start now"
        assert rep["launcher_interstitial"] == {"seen": True, "clicked": True, "control_found": True}
        assert rep["navigation"]["final_url_shape"] == "http://<local>/recap.html"
        assert rep["summary"]["transcript_panel"]["utterances_loaded"] == 5
        assert masking.find_leaks(rep, FORBIDDEN) == []

    def test_probe_rejects_plain_http_remote(self):
        from cli_anything.teams.browser import probe
        with pytest.raises(chrome.BrowserError, match="https"):
            probe.run_probe("http://teams.microsoft.com/x", headless=True)



# ── session detection v2 (teams.cloud.microsoft, MSAL v4, cookies) ──
class TestDetection:
    @pytest.mark.parametrize("host, path, kind", [
        ("teams.cloud.microsoft", "/", "teams"),
        ("teams.microsoft.com", "/v2/", "teams"),
        ("x.teams.cloud.microsoft", "/", "teams"),
        ("teams.microsoft.com", "/dl/launcher/launcher.html", "launcher"),
        ("teams.cloud.microsoft", "/dl/launcher/launcher.html", "launcher"),
        ("login.microsoftonline.com", "/common/oauth2", "login"),
        ("outlook.office.com", "/mail", "microsoft"),
        ("example.org", "/", "other"),
    ])
    def test_host_kind(self, host, path, kind):
        assert chrome.host_kind(host, path) == kind

    def test_cookie_signals_names_only(self):
        anon = [{"domain": "teams.cloud.microsoft", "name": n, "value": "v"}
                for n in ("clocale", "MUIDB", "platformId", "msal.cache.encryption")]
        assert auth.cookie_signals(anon)["session_cookie"] is False
        signed = anon + [{"domain": ".asyncgw.teams.microsoft.com", "name": "skypetoken_asm", "value": "v"},
                         {"domain": "teams.cloud.microsoft", "name": "authtoken", "value": "SECRET"}]
        sig = auth.cookie_signals(signed)
        assert sig["session_cookie"] and sig["session_cookie_names"] == ["authtoken", "skypetoken_asm"]
        assert "SECRET" not in json.dumps(sig)
        other = [{"domain": "outlook.office.com", "name": "authtoken", "value": "v"}]
        assert auth.cookie_signals(other)["session_cookie"] is False

    def test_classify_combinations(self):
        cookie = {"session_cookie": True}
        cloud = "https://teams.cloud.microsoft/"
        assert auth.classify(cloud, {}, cookie) == "signed_in"
        assert auth.classify(cloud, {"msal_id_tokens": 1}) == "signed_in"
        assert auth.classify(cloud, {}) == "pending"
        assert auth.classify(cloud, {"login_form": True}, cookie) == "signed_out"
        assert auth.classify("https://outlook.office.com/x", {}, cookie) == "pending"
        assert auth.classify("https://teams.microsoft.com/dl/launcher/launcher.html", {}, cookie) == "signed_in"

    def test_explain_has_no_url(self):
        r = {"state": "pending", "kind": "teams", "host_shape": "teams.cloud.microsoft",
             "cookies": {"session_cookie": False}, "app_shell": False}
        assert auth.explain(r) == "página do Teams: ainda sem cookie de sessão do Teams, interface do aplicativo"
        r = dict(r, kind="microsoft", host_shape="outlook.office.com")
        assert "outlook.office.com" in auth.explain(r) and "http" not in auth.explain(r)

    @pytest.mark.parametrize("name, shape", [
        ("msal.2|aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee.ffffffff-0000-1111-2222-333333333333|login.windows.net|idtoken|x",
         "msal.2|<guid>.<guid>|login.windows.net|idtoken|x"),
        ("tmp.auth.v1.x.Token.https://acmesintetica-my.sharepoint.com/", "tmp.auth.v1.x.Token.https://<host>/"),
        ("cache.fulana@acmesintetica.example", "<email>"),  # over-masking is fine
        ("19:fulana@acme.example", "19:<email>"),
        ("user-1234567", "user-<n>"),
    ])
    def test_key_shape(self, name, shape):
        assert auth.key_shape(name) == shape

    def test_confirm_reading(self):
        base = {"kind": "teams", "signals": {"login_form": False}, "cookies": {}, "app_shell": True}
        assert auth.confirm_reading(base)[0] is True
        assert auth.confirm_reading(dict(base, app_shell=False))[0] is False
        assert auth.confirm_reading(dict(base, kind="login"))[0] is False
        assert auth.confirm_reading(dict(base, signals={"login_form": True}))[0] is False


class TestProfileLock:
    def _lock(self, target):
        prof = chrome.profile_dir()
        os.makedirs(prof, exist_ok=True)
        os.symlink(target, os.path.join(prof, "SingletonLock"))
        return prof

    def test_stale_lock_dead_pid_is_free(self):
        import socket
        prof = self._lock(f"{socket.gethostname()}-999999")
        assert chrome.profile_holder(prof) is None and not chrome.profile_in_use(prof)
        assert auth.status()["profile_in_use"] is False
        auth.logout()  # allowed: lock is stale

    def test_live_pid_that_is_not_chrome_is_free(self):
        import socket
        prof = self._lock(f"{socket.gethostname()}-{os.getpid()}")
        assert chrome.profile_holder(prof) is None

    def test_lock_from_other_host_counts(self):
        prof = self._lock("outra-maquina.local-1234")
        h = chrome.profile_holder(prof)
        assert h and h["other_host"] and h["holder"] == "Google Chrome"
        with pytest.raises(chrome.BrowserError, match="em uso por Google Chrome"):
            auth.logout()

    def test_prog_name_follows_invocation(self, monkeypatch):
        from cli_anything.teams.core.progname import prog_name
        for argv0, expected in (("/x/bin/sea-teams", "sea-teams"), ("/x/bin/cli-anything-teams",
                                "cli-anything-teams"), ("/x/teams_cli.py", "cli-anything-teams")):
            monkeypatch.setattr("sys.argv", [argv0])
            assert prog_name() == expected
        assert chrome.describe_command("/x/py /y/bin/sea-teams auth login") == "sea-teams auth login"
        assert "Ctrl+C" in chrome.busy_message({"holder": "sea-teams meeting fetch", "holder_pid": 3, "pid": 4})

    def test_describe_command(self):
        cmd = "/x/tools/bin/python /x/.local/bin/cli-anything-teams auth login --timeout 600"
        assert chrome.describe_command(cmd) == "cli-anything-teams auth login"
        assert chrome.describe_command("/x/node /y/cli.js run-driver") == "node"
        msg = chrome.busy_message({"holder": "cli-anything-teams auth login", "holder_pid": 42, "pid": 7})
        assert "cli-anything-teams auth login (pid 42)" in msg and "Ctrl+C" in msg


@needs_chrome
class TestDetectionWithChrome:
    @pytest.fixture(autouse=True)
    def _fast(self, monkeypatch):
        monkeypatch.setattr(auth, "MIN_SETTLE", 0)
        monkeypatch.setattr(auth, "POLL_SECONDS", 0.5)
        monkeypatch.setenv("CLI_ANYTHING_TEAMS_TEST_HOSTS", "127.0.0.1")

    def test_msal_v4_keys_without_cookie(self, monkeypatch):
        with SyntheticServer() as srv:
            monkeypatch.setenv("CLI_ANYTHING_TEAMS_START_URL", srv.url("/msal-v4.html"))
            st = auth.status(check=True, timeout=15, debug=True)
        assert st["state"] == "signed_in" and st["signals"]["msal_accounts"] == 1
        assert st["signals"]["session_cookie"] is False and st["signals"]["app_shell"] is True
        diag_path = st["diagnostics_path"]
        assert mode(diag_path) == 0o600 and mode(os.path.dirname(diag_path)) == 0o700
        diag = json.load(open(diag_path, encoding="utf-8"))
        assert masking.find_leaks(diag, FORBIDDEN) == []
        shapes = diag["readings"][-1]["pages"][0]["storage_key_shapes"]
        assert "msal.2|<guid>.<guid>|login.windows.net|idtoken|x|y||" in shapes
        assert "<email>" in shapes
        assert "enc" not in json.dumps(diag["readings"])  # no storage values

    def test_session_cookie_without_msal(self, monkeypatch):
        with SyntheticServer() as srv:
            monkeypatch.setenv("CLI_ANYTHING_TEAMS_START_URL", srv.url("/app-cookie.html"))
            st = auth.status(check=True, timeout=15)
        assert st["state"] == "signed_in" and st["signals"]["session_cookie"] is True
        assert st["signals"]["msal_accounts"] == 0

    def test_app_shell_alone_is_not_enough(self, monkeypatch):
        with SyntheticServer() as srv:
            monkeypatch.setenv("CLI_ANYTHING_TEAMS_START_URL", srv.url("/app-shell.html"))
            st = auth.status(check=True, timeout=3)
        assert st["state"] == "indeterminate"
        assert "cookie de sessão" in st["reason"]

    def test_login_reports_progress_and_accepts_confirmation(self, monkeypatch):
        msgs = []
        presses = iter([False, True])
        with SyntheticServer() as srv:
            monkeypatch.setenv("CLI_ANYTHING_TEAMS_START_URL", srv.url("/app-shell.html"))
            res = auth.login(timeout=20, notify=msgs.append, progress_every=0.5, hint_after=1,
                             enter_pressed=lambda: next(presses, True), headless=True)
        assert res["detected_by"] == "owner_confirmed"
        assert any("[" in m and "página do Teams" in m for m in msgs)
        assert any("pressione Enter" in m for m in msgs)
        assert any(m.startswith("Confirmado") for m in msgs)
        assert not any("http" in m for m in msgs)
        assert auth.load_record()["detected_by"] == "owner_confirmed"

    def test_login_times_out_with_explanation(self, monkeypatch):
        with SyntheticServer() as srv:
            monkeypatch.setenv("CLI_ANYTHING_TEAMS_START_URL", srv.url("/empty.html"))
            with pytest.raises(chrome.BrowserError, match="última leitura: página do Teams: ainda sem cookie"):
                auth.login(timeout=2, notify=lambda m: None, hint_after=99, headless=True)

    def test_busy_profile_fails_fast(self, monkeypatch):
        import time as _t
        with SyntheticServer() as srv:
            monkeypatch.setenv("CLI_ANYTHING_TEAMS_START_URL", srv.url("/empty.html"))
            with chrome.open_context(headless=True):
                t0 = _t.monotonic()
                with pytest.raises(chrome.BrowserError, match="está em uso por"):
                    auth.status(check=True)
                from cli_anything.teams.browser import probe
                with pytest.raises(chrome.BrowserError, match="está em uso por"):
                    probe.run_probe(srv.url("/recap.html"), headless=True)
                assert _t.monotonic() - t0 < 5
            assert not chrome.profile_in_use()


@needs_chrome
class TestJoinGuard:
    def test_meet_launcher_is_not_crossed(self, tmp_path):
        from cli_anything.teams.browser import probe
        with SyntheticServer() as srv:
            rep = probe.run_probe(srv.url("/meet/launcher.html"), wait=1.0, headless=True,
                                  output=str(tmp_path / "m.json"))
            assert srv.danger_clicks == 0
        li = rep["launcher_interstitial"]
        assert li["seen"] and not li["clicked"] and li["blocked_by_guard"]
        assert rep["navigation"]["final_url_shape"] == "http://<local>/meet/launcher.html"

    def test_prejoin_screen_no_interaction_no_media(self, tmp_path):
        from cli_anything.teams.browser import probe
        with SyntheticServer() as srv:
            rep = probe.run_probe(srv.url("/prejoin.html"), wait=1.5, headless=True,
                                  output=str(tmp_path / "p.json"))
            assert srv.danger_clicks == 0
            assert srv.media == {"/media-granted": 0, "/media-denied": 1}
        assert rep["prejoin_screen"] is True
        assert rep["transcript_tab"]["clicked"] is False and "skipped" in rep["transcript_tab"]

    @pytest.mark.parametrize("label, blocked", [
        ("Ingressar agora", True), ("Join now", True), ("Continuar neste navegador | "
                                                        "Ingressar na reunião deste navegador", True),
        ("Iniciar gravação", True), ("Aceitar", True), ("Enviar", True), ("Ligar câmera", True),
        ("Exibir recapitulação", False), ("Transcrição", False), ("Ir para o mês anterior", False),
        ("Gravações e transcrições", False),
    ])
    def test_forbidden_vocabulary(self, label, blocked):
        from cli_anything.teams.browser import probe
        assert bool(probe.FORBIDDEN_CONTROL.search(label)) is blocked


@needs_chrome
class TestCalendarProbe:
    def test_finds_event_and_opens_recap_without_writing_title(self, monkeypatch, tmp_path):
        from cli_anything.teams.browser import probe
        monkeypatch.setattr(auth, "MIN_SETTLE", 0)
        monkeypatch.setenv("CLI_ANYTHING_TEAMS_TEST_HOSTS", "127.0.0.1")
        with SyntheticServer() as srv:
            monkeypatch.setenv("CLI_ANYTHING_TEAMS_START_URL", srv.url("/cal-home.html"))
            rep = probe.run_calendar_probe(CALENDAR_TITLE.lower(), months_back=3, wait=1.5, headless=True,
                                           output=str(tmp_path / "c.json"))
            assert srv.danger_clicks == 0            # never "Ingressar" nor "Aceitar"
        c = rep["calendar"]
        assert rep["session"] == "signed_in"
        assert c["calendar_opened"] and c["view"] == "month" and c["steps_back"] == 1
        assert c["event_found"] and c["event_label"]["has_time"] and c["event_label"]["has_date_or_weekday"]
        assert c["recap_button"] and c["recap_opened"]
        assert any(x["forbidden"] for x in c["event_card_controls"])
        assert rep["summary"]["transcript_panel"]["utterances_loaded"] == 5
        assert masking.find_leaks(rep, FORBIDDEN + [CALENDAR_TITLE, "Zeta", "Trimestral"]) == []
        on_disk = open(rep["report_path"], encoding="utf-8").read()
        assert "Zeta" not in on_disk

    def test_title_not_found(self, monkeypatch, tmp_path):
        from cli_anything.teams.browser import probe
        monkeypatch.setattr(auth, "MIN_SETTLE", 0)
        monkeypatch.setenv("CLI_ANYTHING_TEAMS_TEST_HOSTS", "127.0.0.1")
        with SyntheticServer() as srv:
            monkeypatch.setenv("CLI_ANYTHING_TEAMS_START_URL", srv.url("/cal-home.html"))
            rep = probe.run_calendar_probe("título que não existe", months_back=1, wait=1.0, headless=True,
                                           output=str(tmp_path / "n.json"))
        assert not rep["calendar"]["event_found"] and rep["calendar"]["steps_back"] == 1
