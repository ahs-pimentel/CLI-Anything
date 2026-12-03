"""``meeting list`` / ``meeting fetch``: parsing, completeness and the browser flow.

Browser tests drive the installed Chrome over SYNTHETIC local pages
(tests/fixtures/synthetic_teams.py) with temporary profiles; skipped without
Playwright or Chrome.
"""

from __future__ import annotations

import importlib.util
import os
from datetime import date, datetime

import pytest

from cli_anything.teams.browser import auth, chrome, fetch
from cli_anything.teams.core import library, session, transcript
from cli_anything.teams.tests.fixtures.synthetic_teams import (
    ENTRY_COUNT, GUID, SyntheticTeams, entry_seconds,
)


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CLI_ANYTHING_TEAMS_HOME", str(tmp_path / "state"))
    monkeypatch.delenv("CLI_ANYTHING_TEAMS_CHROME_PROFILE", raising=False)
    os.makedirs(tmp_path / "home")
    session._secured.clear()


def _ev(title="[Acme_RJ] - Portal do Aluno - Kickoff", start="2026-11-10T10:00", end="2026-11-10T11:00"):
    return fetch.CalendarEvent(title=title, start=datetime.fromisoformat(start),
                               end=datetime.fromisoformat(end))


# ── parsing ──────────────────────────────────────────────────────
class TestParsing:
    def test_event_label_pt(self):
        ev = fetch.parse_event_label("[Acme_RJ] - Portal, fase 2 - Kickoff, 15:00 para 16:30, "
                                     "Quinta-feira, 27 de Novembro de 2026, Reunião do Microsoft Teams, Ocupado")
        assert ev.title == "[Acme_RJ] - Portal, fase 2 - Kickoff"
        assert ev.start == datetime(2026, 11, 27, 15, 0) and ev.end == datetime(2026, 11, 27, 16, 30)
        ev = fetch.parse_event_label("Daily, 9:05 a 9:20, Terça-feira, 03 de Março de 2026, x")
        assert ev.start == datetime(2026, 3, 3, 9, 5)

    def test_icon_prefix_is_dropped(self):
        for pre in ("Ícone de reunião, ", "Ícone de promoção, ", "Icon, "):
            ev = fetch.parse_event_label(pre + "[Lumen] - App - Revisão, 16:00 para 17:00, Sexta-feira, "
                                               "27 de Novembro de 2026, x")
            assert ev.title == "[Lumen] - App - Revisão"

    def test_event_label_en_and_invalid(self):
        ev = fetch.parse_event_label("Sync, 3:00 PM to 4:00 PM, Tuesday, November 3, 2026, Busy")
        assert ev.start == datetime(2026, 11, 3, 15, 0) and ev.end.hour == 16
        assert fetch.parse_event_label("Feriado, Quarta-feira, 18 de Novembro de 2026, dia inteiro") is None
        assert fetch.parse_event_label("Mês, 10:00 para 11:00, Sexta-feira, 31 de Fevereiro de 2026") is None

    @pytest.mark.parametrize("text, secs", [("0:37", 37), ("3:25", 205), ("52:42", 3162),
                                            ("1:02:03", 3723), ("", None), ("ab", None)])
    def test_clock(self, text, secs):
        assert fetch.parse_clock(text) == secs

    def test_select_events(self):
        evs = [_ev(), _ev("[Lumen] - App - Revisão", "2026-11-12T14:00", "2026-11-12T15:00"),
               _ev("[Lumen] - App - Revisão", "2026-11-12T16:00", "2026-11-12T17:00"),
               _ev("[Acme_RJ] - Portal do Aluno - Kickoff", "2026-11-10T10:00", "2026-11-10T11:00")]
        assert len(fetch.select_events(evs, "kickoff", since=date(2026, 11, 10), until=date(2026, 11, 10))) == 1
        assert len(fetch.select_events(evs, "REVISAO", since=date(2026, 11, 12), until=date(2026, 11, 12))) == 2
        one = fetch.select_events(evs, "revisão", since=date(2026, 11, 12), until=date(2026, 11, 12), at="16:05")
        assert len(one) == 1 and one[0].start.hour == 16
        assert fetch.select_events(evs, "revisão", since=date(2026, 11, 12), until=date(2026, 11, 12),
                                   at="09:00") == []
        assert fetch.select_events(evs, "kickoff", since=date(2026, 11, 11), until=date(2026, 11, 30)) == []

    def test_organizer(self):
        assert fetch.organizer_status("…\nVocê é o organizador.\n…") is True
        assert fetch.organizer_status("Fulana é a organizadora.") is False
        assert fetch.organizer_status("Sem informação") is None


# ── completeness and document ────────────────────────────────────
def _read(n=10, declared=10, bottom=True, stalled=False, skip=(), times=None):
    entries = {}
    for k in range(n):
        if k in skip:
            continue
        entries[f"{GUID}/{k}"] = {
            "id": f"{GUID}/{k}", "pos": k + 1, "setsize": declared, "event": k == 0,
            "speaker": "Rita Moreira - 3301" if k % 2 else "Caio Nunes",
            "time": (times[k] if times else f"0:{10 + k:02d}"), "text": "" if k == 0 else f"fala {k}"}
    return fetch.PanelRead(entries, declared, bottom, stalled, steps=3, seconds=1.0)


class TestCompleteness:
    def test_complete(self):
        c = fetch.check_completeness(_read())
        assert c["complete"] and c["entries_read"] == 10 and c["last_read_is_last"]

    def test_missing_position(self):
        c = fetch.check_completeness(_read(skip=(5,)))
        assert not c["complete"] and c["missing_positions"] == 1 and c["first_missing_positions"] == [6]

    def test_declared_total_differs(self):
        c = fetch.check_completeness(_read(declared=12))
        assert not c["complete"] and c["missing_positions"] == 2 and c["last_read_is_last"] is False

    def test_stalled_or_not_at_bottom(self):
        assert not fetch.check_completeness(_read(stalled=True))["complete"]
        assert not fetch.check_completeness(_read(bottom=False))["complete"]

    def test_times_must_be_monotonic(self):
        times = [f"0:{10 + k:02d}" for k in range(10)]
        times[6] = "0:01"
        c = fetch.check_completeness(_read(times=times))
        assert not c["complete"] and c["times_monotonic"] is False

    def test_document_shape(self):
        read = _read()
        doc = fetch.build_document(read, _ev(), fetch.check_completeness(read), organizer_is_owner=True)
        assert doc["source"]["kind"] == "browser-session" and doc["source"]["format"] == "teams-web"
        assert doc["stats"]["segment_count"] == 9 and doc["stats"]["dropped_notices"] == 1
        seg = doc["segments"][0]
        assert seg["utterance_key"] == f"{GUID}/1" and seg["end_estimated"] is True
        d = doc["meeting"]["date"]
        assert d["value"] == "2026-11-10" and d["source"] == "calendar" and d["estimated"] is False
        assert doc["meeting"]["catalog"]["client"] == "Acme_RJ"
        assert doc["meeting"]["start_time"] == "10:00"
        assert any("horário de fim" in w for w in doc["warnings"])
        assert not doc["meeting"].get("partial")
        assert transcript.validate_document(doc)

    def test_third_party_and_unknown_organizer_warnings(self):
        read = _read()
        c = fetch.check_completeness(read)
        other = fetch.build_document(read, _ev(), c, organizer_is_owner=False)
        assert any("não liberou o download" in w for w in other["warnings"])
        unknown = fetch.build_document(read, _ev(), c, organizer_is_owner=None)
        assert any("não foi possível determinar" in w for w in unknown["warnings"])

    def test_partial_flag(self):
        read = _read(skip=(4,))
        doc = fetch.build_document(read, _ev(), fetch.check_completeness(read), True, partial=True)
        assert doc["meeting"]["partial"] is True and doc["warnings"][0].startswith("TRANSCRIÇÃO PARCIAL")

    def test_store_document_does_not_duplicate(self):
        read = _read()
        doc = fetch.build_document(read, _ev(), fetch.check_completeness(read), True)
        a = library.store_document(doc, "Kickoff.teams-web")
        assert a["status"] == "imported"
        doc2 = fetch.build_document(read, _ev(), fetch.check_completeness(read), True)
        assert library.store_document(doc2, "Kickoff.teams-web")["status"] == "kept"
        read3 = _read(n=12, declared=12)
        doc3 = fetch.build_document(read3, _ev(), fetch.check_completeness(read3), True)
        b = library.store_document(doc3, "Kickoff.teams-web")
        assert b["status"] == "updated" and b["path"] == a["path"]
        assert len(os.listdir(library.library_dir())) == 1
        entry = library.list_entries()["transcripts"][0]
        assert entry["date"]["estimated"] is False and entry["date"]["value"] == "2026-11-10"


# ── browser flow over the synthetic Teams ────────────────────────
def _browser_available() -> bool:
    return importlib.util.find_spec("playwright") is not None and (
        os.path.isdir(chrome.CHROME_APP_MAC) or os.name != "posix")


needs_chrome = pytest.mark.skipif(not _browser_available(), reason="Playwright ou Google Chrome ausente")


@pytest.fixture
def teams(monkeypatch):
    monkeypatch.setattr(auth, "MIN_SETTLE", 0)
    monkeypatch.setattr(auth, "POLL_SECONDS", 0.3)
    monkeypatch.setattr(fetch, "WARMUP_SECONDS", 0)
    monkeypatch.setattr(fetch, "NAV_PAUSE", 0.2)
    monkeypatch.setattr(fetch, "SCROLL_PAUSE", 0.15)
    monkeypatch.setattr(fetch, "CARD_WAIT", 4.0)
    monkeypatch.setattr(fetch, "SETTLE_MIN", 0.5)
    monkeypatch.setenv("CLI_ANYTHING_TEAMS_TEST_HOSTS", "127.0.0.1")
    with SyntheticTeams() as srv:
        monkeypatch.setenv("CLI_ANYTHING_TEAMS_START_URL", srv.url("/teams.html"))
        yield srv


@needs_chrome
class TestFetchFlow:
    def test_fetch_complete_and_store(self, teams):
        res = fetch.fetch_meeting("kickoff", day=date(2026, 11, 10), timeout=120)
        c = res["completeness"]
        assert c["complete"] and c["entries_read"] == ENTRY_COUNT and c["declared_total"] == ENTRY_COUNT
        assert c["text_conflicts_between_windows"] == 0 and c["scroll_steps"] > 3
        doc = res["doc"]
        assert doc["stats"]["segment_count"] == ENTRY_COUNT - 1          # minus the "started" event
        assert doc["segments"][-1]["start"] == entry_seconds(ENTRY_COUNT - 1)
        assert doc["meeting"]["organizer_is_owner"] is True
        assert doc["segments"][6]["start"] == 540 and doc["segments"][6]["speaker"] == "Rita Moreira - 3301"
        assert all(not s["text"].startswith(("cópia", "pré-carregada")) for s in doc["segments"])
        assert teams.danger_clicks == 0
        stored = library.store_document(doc, "Kickoff.teams-web")
        assert stored["status"] == "imported"

    def test_ambiguous_then_time(self, teams):
        with pytest.raises(fetch.AmbiguousMeeting) as exc:
            fetch.fetch_meeting("revisao", day=date(2026, 11, 12), timeout=120)
        assert exc.value.exit_code == 5 and len(exc.value.details["candidates"]) == 2
        res = fetch.fetch_meeting("revisao", day=date(2026, 11, 12), at="16:00", timeout=120)
        assert res["event"].start.hour == 16 and res["organizer_is_owner"] is False
        assert any("não liberou o download" in w for w in res["doc"]["warnings"])
        assert teams.danger_clicks == 0

    def test_not_found_and_no_recap(self, teams):
        with pytest.raises(fetch.MeetingNotFound) as exc:
            fetch.fetch_meeting("inexistente", day=date(2026, 11, 10), timeout=120)
        assert exc.value.exit_code == 4 and exc.value.details["searched"]["events_in_window"] == 1
        with pytest.raises(fetch.NoRecap) as exc:
            fetch.fetch_meeting("sem gravação", day=date(2026, 11, 13), timeout=120)
        assert exc.value.exit_code == 6

    def test_stalled_panel_is_not_saved_unless_partial(self, teams):
        with pytest.raises(fetch.IncompleteTranscript) as exc:
            fetch.fetch_meeting("leitura travada", day=date(2026, 11, 14), timeout=120)
        assert exc.value.exit_code == 8 and exc.value.details["completeness"]["missing_positions"] > 0
        res = fetch.fetch_meeting("leitura travada", day=date(2026, 11, 14), timeout=120, allow_partial=True)
        assert res["doc"]["meeting"]["partial"] is True
        assert res["completeness"]["complete"] is False

    def test_declared_total_mismatch(self, teams):
        with pytest.raises(fetch.IncompleteTranscript) as exc:
            fetch.fetch_meeting("total divergente", day=date(2026, 11, 16), timeout=120)
        comp = exc.value.details["completeness"]
        assert comp["declared_total"] == ENTRY_COUNT + 10 and comp["missing_positions"] == 10

    def test_recap_without_transcript_tab(self, teams):
        with pytest.raises(fetch.NoTranscript) as exc:
            fetch.fetch_meeting("sem aba", day=date(2026, 11, 17), timeout=120)
        assert exc.value.exit_code == 7

    def test_range_across_months(self, teams):
        res = fetch.fetch_meeting("planejamento", since=date(2026, 10, 1), until=date(2026, 11, 30), timeout=180)
        assert res["event"].start.date() == date(2026, 10, 20) and res["completeness"]["complete"]

    def test_list_meetings(self, teams):
        data = fetch.list_meetings(date(2026, 11, 10), date(2026, 11, 17), timeout=180)
        by = {(e["date"], e["start"]): e for e in data["events"]}
        assert len(data["events"]) == 7                     # all-day event left out
        assert by[("2026-11-10", "10:00")]["recap"] is True
        assert by[("2026-11-13", "09:00")]["recap"] is False
        assert by[("2026-11-12", "14:00")]["organizer_is_owner"] is False
        assert by[("2026-11-16", "15:00")]["organizer_is_owner"] is None
        assert teams.danger_clicks == 0

    def test_session_expired(self, teams, monkeypatch):
        monkeypatch.setenv("CLI_ANYTHING_TEAMS_START_URL", teams.url("/login.html"))
        with pytest.raises(fetch.SessionExpired) as exc:
            fetch.fetch_meeting("kickoff", day=date(2026, 11, 10), timeout=60)
        assert exc.value.exit_code == 3

    def test_busy_profile(self, teams):
        with chrome.open_context(headless=True):
            with pytest.raises(chrome.ProfileBusy) as exc:
                fetch.fetch_meeting("kickoff", day=date(2026, 11, 10), timeout=60)
        assert exc.value.exit_code == 10
