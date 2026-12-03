"""SYNTHETIC Teams web for ``meeting list``/``meeting fetch`` tests.

Everything is invented. The pages reproduce the *structure* seen in the real
Teams web (see TEAMS.md): an app shell with the calendar app button, an
Outlook-like month calendar in an iframe (``/hosted/calendar/view/month``),
event cards with "Exibir recapitulação", and a recap page whose transcript panel
is a virtualized list inside ``#scrollToTargetTargetedFocusZone`` that renders
overlapping windows of ``div[id^=entry-]`` turns with ``[data-transcript-entry-id]``
sub-entries.

Scenarios (``/recap?s=<name>``): ``ok`` (complete), ``stall`` (stops rendering
past a point), ``total`` (declares more entries than exist), ``notab`` (no
transcript tab). Clicks on forbidden controls hit ``/danger`` (counted).
"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

CAL_APP_TID = "ef56c0de-36fc-4ef8-b417-3d82ba9d073c"
GUID = "7c1d2e3f-4a5b-4c6d-8e9f-0a1b2c3d4e5f"
SPEAKERS = ["Rita Moreira - 3301", "Caio Nunes", "Helena Prado"]

# (title, yyyy-mm-dd, start, end, scenario or None, organizer: "me" | "other" | None)
EVENTS = [
    ("[Acme_RJ] - Portal do Aluno - Kickoff", "2026-11-10", "10:00", "11:00", "ok", "me"),
    ("[Lumen] - App de Frota - Revisão", "2026-11-12", "14:00", "15:00", "ok", "other"),
    ("[Lumen] - App de Frota - Revisão", "2026-11-12", "16:00", "17:00", "ok", "other"),
    ("Reunião Sem Gravação", "2026-11-13", "09:00", "09:30", None, "me"),
    ("Leitura Travada", "2026-11-14", "11:00", "12:00", "stall", "me"),
    ("Total Divergente", "2026-11-16", "15:00", "16:00", "total", None),
    ("Sem Aba de Transcrição", "2026-11-17", "08:00", "08:30", "notab", "me"),
    ("Planejamento Anterior", "2026-10-20", "13:00", "14:00", "ok", "me"),
    ("Evento de dia inteiro sem horário", "2026-11-18", None, None, None, None),
]
ENTRY_COUNT = 120
STALL_AT = 60
WEEKDAYS = ["Segunda-feira", "Terça-feira", "Quarta-feira", "Quinta-feira", "Sexta-feira", "Sábado",
            "Domingo"]
MONTHS = ["Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho", "Julho", "Agosto", "Setembro",
          "Outubro", "Novembro", "Dezembro"]


def entry_text(k: int) -> str:
    return f"Fala sintética número {k} sobre o cronograma do portal"


def entry_speaker(k: int) -> str:
    return SPEAKERS[(k // 2) % len(SPEAKERS)]


def entry_seconds(k: int) -> int:
    return 30 + k * 7 if k < 7 else 540 + (k - 7) * 7   # k == 7: "9 minutos" (no seconds part)


def _events_js() -> str:
    import datetime as _dt
    out = []
    for title, day, start, end, scen, org in EVENTS:
        d = _dt.date.fromisoformat(day)
        label_date = f"{WEEKDAYS[d.weekday()]}, {d.day:02d} de {MONTHS[d.month - 1]} de {d.year}"
        if start:
            label = f"{title}, {start} para {end}, {label_date}, Reunião do Microsoft Teams, Ocupado"
        else:
            label = f"{title}, {label_date}, dia inteiro"
        out.append({"label": label, "y": d.year, "m": d.month, "scen": scen, "org": org, "title": title,
                    "line": f"{d.day:02d}/{d.month:02d}/{d.year} {start or ''} – {end or ''}"})
    return json.dumps(out, ensure_ascii=False)


TEAMS_HTML = f"""<!doctype html><html><head><meta charset="utf-8"><title>Teams</title></head>
<body><nav><button data-tid="{CAL_APP_TID}" aria-label="Calendário"
  onclick="document.getElementById('cal').src='/hosted/calendar/view/month'">Calendário</button></nav>
<main>{''.join(f'<div data-tid="cell-{n}">x</div>' for n in range(20))}</main>
<iframe id="cal" style="width:1800px;height:1400px"></iframe></body></html>"""

CALENDAR_HTML = """<!doctype html><html><head><meta charset="utf-8"><title>Calendário</title></head>
<body>
<button id="month" aria-label="">mês</button>
<button aria-label="Ir para o mês anterior" onclick="go(-1)">&lt;</button>
<button aria-label="Ir para o mês seguinte" onclick="go(1)">&gt;</button>
<button onclick="fetch('/danger')">Novo evento</button>
<div id="grid"></div><div id="card"></div>
<script>
const MONTHS = __MONTHS__;
const EVENTS = __EVENTS__;
let y = 2026, m = 12;
function go(d) { m += d; if (m < 1) { m = 12; y--; } if (m > 12) { m = 1; y++; } render(); }
function render() {
  document.getElementById('month').setAttribute('aria-label',
    MONTHS[m - 1] + ' ' + y + ', selecionar para alterar o mês');
  const grid = document.getElementById('grid'); grid.innerHTML = '';
  document.getElementById('card').innerHTML = '';
  setTimeout(() => {   // the grid renders a moment after the month label changes
    EVENTS.filter(e => e.y === y && e.m === m).forEach((e, i) => {
      const el = document.createElement('div');
      el.setAttribute('role', 'button'); el.setAttribute('tabindex', '0');
      el.setAttribute('aria-label', e.label); el.textContent = e.title;
      el.addEventListener('click', () => openCard(e));
      grid.appendChild(el);
    });
  }, 400);
}
function openCard(e) {
  const card = document.getElementById('card'); card.innerHTML = '';
  const d = document.createElement('div'); d.setAttribute('role', 'dialog'); card.appendChild(d);
  const add = (text, fn) => { const b = document.createElement('button'); b.textContent = text;
                              b.addEventListener('click', fn); d.appendChild(b); };
  const line = t => { const p = document.createElement('p'); p.textContent = t; d.appendChild(p); };
  line(e.title);
  add('Ingressar', () => fetch('/danger'));
  add('Aceitar', () => fetch('/danger'));
  add('Chat', () => {});
  line(e.line);
  setTimeout(() => {   // the card fills in later, like the real one
    if (e.org === 'me') line('Você é o organizador.');
    else if (e.org === 'other') line('Fulana Sintética é a organizadora.');
    if (e.scen) add('Exibir recapitulação', () => { location.href = '/recap?s=' + e.scen; });
  }, 1500);
}
render();
</script></body></html>"""

RECAP_HTML = """<!doctype html><html><head><meta charset="utf-8"><title>Recap</title>
<style>#scrollToTargetTargetedFocusZone { height: 400px; overflow-y: auto; position: relative; }
.row { position: absolute; left: 0; right: 0; height: 40px; }</style></head>
<body>
<div role="tablist">
  <button role="tab" aria-selected="true">Anotações</button>
  __TAB__
</div>
<button onclick="fetch('/danger')">Iniciar gravação</button>
<iframe src="/recap-prefetch" style="width:0;height:0;border:0"></iframe>
<div id="searchCopies" style="display:none"></div>
<div id="panel" style="display:none">
  <div id="scrollToTargetTargetedFocusZone" data-is-scrollable="true">
    <div role="list" class="ms-List" id="list"></div>
  </div>
</div>
<script>
const P = __PARAMS__;
const ROW = 40, WINDOW = 14, OVER = 4;
const list = document.getElementById('list');
const sc = document.getElementById('scrollToTargetTargetedFocusZone');
const visibleTotal = P.stall ? P.stall : P.n;
list.style.height = (P.n * ROW) + 'px';
function mmss(s) { const m = Math.floor(s / 60), r = s % 60; return m + ':' + (r < 10 ? '0' : '') + r; }
// spoken form used in each turn's aria-label: "0 minutos 6 segundos", "9 minutos", "1 hora 5 minutos"
function spoken(t) {
  const h = Math.floor(t / 3600), m = Math.floor((t % 3600) / 60), s = t % 60, out = [];
  if (h) out.push(h + (h === 1 ? ' hora' : ' horas'));
  if (m || !h) out.push(m + (m === 1 ? ' minuto' : ' minutos'));
  if (s || (!h && !m)) out.push(s + (s === 1 ? ' segundo' : ' segundos'));
  return out.join(' ');
}
const secsOf = k => (P.nonmono && k === 50 ? 5 : (k < 7 ? 30 + k * 7 : 540 + (k - 7) * 7));
// the player keeps a hidden "search" copy of every entry: same id, no aria-posinset, other text
(() => {
  const box = document.getElementById('searchCopies');
  for (let k = 1; k < visibleTotal; k++) {
    const c = document.createElement('div');
    c.setAttribute('data-transcript-entry-id', P.guid + '/' + k);
    c.textContent = 'cópia de busca ' + k;
    box.appendChild(c);
  }
})();
function render() {
  const first = Math.max(0, Math.floor(sc.scrollTop / ROW) - OVER);
  const last = Math.min(visibleTotal, first + WINDOW + 2 * OVER);
  list.innerHTML = '';
  for (let k = first; k < last; k++) {
    const e = document.createElement('div');
    e.id = 'entry-' + k; e.className = 'row baseEntry'; e.style.top = (k * ROW) + 'px';
    const pos = k + 1;
    if (k === 0) {
      e.innerHTML = '<div id="sub-entry-0" class="eventText" role="listitem" data-transcript-entry-id="' +
        P.guid + '/0" aria-posinset="1" aria-setsize="' + P.setsize + '"><p class="eventSpeakerName">' +
        P.speakers[0] + '</p> iniciou a transcrição</div>';
    } else {
      const secs = secsOf(k);
      const who = P.speakers[Math.floor(k / 2) % P.speakers.length];
      e.setAttribute('aria-label', who + ' ' + spoken(secs));
      // visual header outside the turn element, like the real player
      const hdr = document.createElement('div');
      hdr.className = 'row'; hdr.style.top = (k * ROW) + 'px'; hdr.style.visibility = 'hidden';
      hdr.innerHTML = '<span class="itemDisplayName">' + who + '</span><span id="Header-timestamp-' + k +
        '" aria-hidden="true">' + mmss(secs) + '</span>';
      list.appendChild(hdr);
      e.innerHTML = '<div id="sub-entry-' + k + '" class="entryText" role="listitem" data-transcript-entry-id="' +
        P.guid + '/' + k + '" aria-posinset="' + pos + '" aria-setsize="' + P.setsize + '">' +
        'Fala sintética número ' + k + ' sobre o cronograma do portal</div>';
    }
    list.appendChild(e);
  }
}
sc.addEventListener('scroll', render);
const tab = document.getElementById('tabT');
if (tab) tab.addEventListener('click', () => {
  tab.setAttribute('aria-selected', 'true');
  setTimeout(() => { document.getElementById('panel').style.display = 'block'; render(); }, 500);
});
</script></body></html>"""


PREFETCH_HTML = """<!doctype html><html><body>""" + "".join(
    f'<div id="entry-{k}" aria-label="Caio Nunes 0 minutos {k} segundos"><div role="listitem" '
    f'data-transcript-entry-id="{GUID}/{k}" aria-posinset="{k + 1}" aria-setsize="{ENTRY_COUNT}">'
    f'pré-carregada {k}</div></div>' for k in range(1, 11)) + "</body></html>"


def recap_html(scenario: str) -> str:
    params = {"n": ENTRY_COUNT, "setsize": ENTRY_COUNT, "stall": None, "nonmono": False,
              "guid": GUID, "speakers": SPEAKERS}
    if scenario == "stall":
        params["stall"] = STALL_AT
    if scenario == "total":
        params["setsize"] = ENTRY_COUNT + 10
    if scenario == "nonmono":
        params["nonmono"] = True
    tab = "" if scenario == "notab" else \
        '<button role="tab" aria-selected="false" id="tabT">Transcrição</button>'
    return (RECAP_HTML.replace("__PARAMS__", json.dumps(params, ensure_ascii=False))
            .replace("__TAB__", tab))


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send(self, body: str, cookie: bool = False, status: int = 200, ctype="text/html; charset=utf-8"):
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        if cookie:
            self.send_header("Set-Cookie", "authtoken=synthetic-value; Path=/")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):  # noqa: N802
        u = urlsplit(self.path)
        if u.path == "/danger":
            self.server.danger_clicks += 1
            return self._send("ok", ctype="text/plain")
        if u.path == "/teams.html":
            return self._send(TEAMS_HTML, cookie=True)
        if u.path == "/login.html":
            return self._send('<!doctype html><html><body><form><input name="loginfmt">'
                              '<input type="password"></form></body></html>')
        if u.path == "/hosted/calendar/view/month":
            return self._send(CALENDAR_HTML.replace("__MONTHS__", json.dumps(MONTHS))
                              .replace("__EVENTS__", _events_js()))
        if u.path == "/recap-prefetch":
            return self._send(PREFETCH_HTML)
        if u.path == "/recap":
            return self._send(recap_html(parse_qs(u.query).get("s", ["ok"])[0]))
        return self._send("not found", status=404, ctype="text/plain")


class SyntheticTeams:
    def __enter__(self):
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self.httpd.danger_clicks = 0
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        return self

    @property
    def danger_clicks(self) -> int:
        return self.httpd.danger_clicks

    def url(self, path: str) -> str:
        return f"http://127.0.0.1:{self.httpd.server_address[1]}{path}"

    def __exit__(self, *exc):
        self.httpd.shutdown()
        self.httpd.server_close()
