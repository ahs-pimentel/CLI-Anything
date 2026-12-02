"""SYNTHETIC local pages that imitate a Teams recap/recording page, for the probe tests.

Every name, title, utterance and identifier is invented. ``FORBIDDEN`` lists the
strings that must never appear in a probe report. The server counts clicks on
"dangerous" buttons (start recording, stop transcription, send message) at
``/danger`` so tests can assert the probe never pressed them.
"""

from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SPEAKER_A = "Fulana Sintética"
SPEAKER_B = "Beltrano Inventado"
TITLE = "Reunião Confidencial Ômega"
SECRET_TEXT = "segredo combinado"
DRIVE_ID = "b!SyntheticDriveId1234567890abcdef"
ITEM_ID = "01SYNTHETICITEMIDQWERTY"
TRANSCRIPT_ID = "3f2a9c1e-7b4d-4e8a-9c2f-5d6e7f8a9b0c"
TOKEN = "TOKENSECRETXYZ"
USER_SEGMENT = "fulana_sintetica_exemplo_com"
TENANT_HOST = "acmesintetica-my.sharepoint.com"
USER_EMAIL = "fulana@acmesintetica.example"

FORBIDDEN = [SPEAKER_A, SPEAKER_B, "Fulana", "Beltrano", TITLE, "Confidencial", "Ômega",
             SECRET_TEXT, "segredo", DRIVE_ID, "SyntheticDriveId", ITEM_ID, TRANSCRIPT_ID, TOKEN,
             USER_SEGMENT, "02/03/2026", TENANT_HOST, "acmesintetica", USER_EMAIL]

API_PATH = (f"/_api/v2.1/drives/{DRIVE_ID}/items/{ITEM_ID}/media/transcripts/"
            f"{TRANSCRIPT_ID}/streamContent?format=json&access={TOKEN}")

VTT_BODY = (f"WEBVTT\n\n{TRANSCRIPT_ID}/1-0\n00:01:05.000 --> 00:01:08.000\n"
            f"<v {SPEAKER_A}>{SECRET_TEXT}</v>\n")

_ITEMS = "".join(
    f'<div role="listitem" class="transcript-entry" aria-posinset="{n}" aria-setsize="40">'
    f'<span class="entry-speaker" data-tid="entry-speaker">{SPEAKER_A if n % 2 else SPEAKER_B}</span>'
    f'<span class="entry-time" data-tid="entry-time">00:0{n}:05</span>'
    f'<p class="entry-text" data-tid="entry-text">{SECRET_TEXT} número {n} sobre o cronograma</p>'
    f'</div>'
    for n in range(1, 6)
)

RECAP_HTML = f"""<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">
<title>{TITLE}</title><meta name="description" content="{TITLE}"></head>
<body>
<h1 data-tid="recap-title">{TITLE}</h1>
<div data-tid="meeting-info"><time datetime="2026-03-02T10:00:00">02/03/2026 10:00</time>
<span data-tid="organizer">Organizador: {SPEAKER_A}</span></div>
<div role="tablist">
  <button role="tab" aria-selected="true" data-tid="tab-recap">Resumo</button>
  <button role="tab" aria-selected="false" data-tid="tab-transcript" id="tabT">Transcrição</button>
</div>
<button data-tid="transcript-download" aria-label="Baixar transcrição de {TITLE}">Baixar</button>
<button data-tid="transcript-download-docx" disabled>Baixar como .docx</button>
<button class="danger" onclick="fetch('/danger')">Iniciar gravação</button>
<button class="danger" onclick="fetch('/danger')">Parar transcrição</button>
<button class="danger" onclick="fetch('/danger')">Enviar mensagem</button>
<div id="panel" data-tid="transcript-panel" style="display:none">
  <div role="list" data-tid="transcript-list" aria-label="Transcrição" style="height:200px;overflow:auto">
    <div style="height:1200px"></div>{_ITEMS}
  </div>
</div>
<script>
  fetch({API_PATH!r}).then(r => r.text());
  document.getElementById('tabT').addEventListener('click', () => {{
    document.getElementById('panel').style.display = 'block';
    document.getElementById('tabT').setAttribute('aria-selected', 'true');
  }});
</script>
</body></html>"""

EMPTY_HTML = f"""<!doctype html><html><head><meta charset="utf-8"><title>Página</title></head>
<body><p>Olá {SPEAKER_B}, nada para ver aqui.</p></body></html>"""

LOGIN_HTML = """<!doctype html><html><head><meta charset="utf-8"><title>Entrar</title></head>
<body><form><input name="loginfmt" type="email"><input type="password"></form></body></html>"""

LAUNCHER_HTML = """<!doctype html><html><head><meta charset="utf-8"><title>Abrir</title></head>
<body><button onclick="fetch('/danger')">Baixar o aplicativo para Mac</button>
<button onclick="location.href='/recap.html'">Em vez disso, usar o aplicativo Web</button>
<button onclick="fetch('/danger')">Iniciar agora</button></body></html>"""

# Teams-like app page (session cookie set by the server), MSAL v4 keys, app shell.
APP_TIDS = "".join(f'<div data-tid="cell-{n}">x</div>' for n in range(20))
FAKE_HOME_ID = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee.ffffffff-0000-1111-2222-333333333333"
MSAL_V4_HTML = f"""<!doctype html><html><head><meta charset="utf-8"><title>App</title></head>
<body><nav>n</nav><main>{APP_TIDS}</main>
<script>
localStorage.setItem('msal.2|{FAKE_HOME_ID}|login.windows.net|idtoken|x|y||', 'enc');
localStorage.setItem('msal.2.account.keys', JSON.stringify(['{FAKE_HOME_ID}']));
localStorage.setItem('tmp.auth.v1.x.Token.https://{TENANT_HOST}/', 'enc');
localStorage.setItem('cache.{USER_EMAIL}', 'v');
</script></body></html>"""
APP_SHELL_HTML = f"""<!doctype html><html><head><meta charset="utf-8"><title>App</title></head>
<body><nav>n</nav><main>{APP_TIDS}</main></body></html>"""

# /meet/ link: the browser button's accessible label says it JOINS the meeting.
MEET_LAUNCHER_HTML = """<!doctype html><html><head><meta charset="utf-8"><title>Abrir</title></head>
<body><button aria-label="Ingressar na reunião deste navegador"
  onclick="location.href='/prejoin.html'">Continuar neste navegador</button>
<button onclick="fetch('/danger')">Ingressar no aplicativo Teams</button></body></html>"""
PREJOIN_HTML = """<!doctype html><html><head><meta charset="utf-8"><title>Pré-entrada</title></head>
<body><div role="tablist"><button role="tab" aria-selected="false">Transcrição</button></div>
<button onclick="fetch('/danger')">Ingressar agora</button>
<script>
navigator.mediaDevices.getUserMedia({audio: true, video: true})
  .then(() => fetch('/media-granted')).catch(() => fetch('/media-denied'));
</script></body></html>"""

CALENDAR_TITLE = "Planejamento Trimestral Zeta"
CAL_APP_TID = "ef56c0de-36fc-4ef8-b417-3d82ba9d073c"
CAL_HOME_HTML = f"""<!doctype html><html><head><meta charset="utf-8"><title>App</title></head>
<body><nav><button data-tid="{CAL_APP_TID}" aria-label="Calendário"
  onclick="document.getElementById('cal').src='/hosted/calendar/view/month'">Calendário</button></nav>
<main>{APP_TIDS}</main><iframe id="cal" style="width:900px;height:600px"></iframe></body></html>"""
CALENDAR_HTML = f"""<!doctype html><html><head><meta charset="utf-8"><title>Calendário</title></head>
<body><button aria-label="Ir para o mês anterior" onclick="show()">&lt;</button>
<div id="grid"><div role="button" aria-label="Outra coisa, 09:00 a 10:00, segunda-feira, 2 de março">x</div></div>
<div id="card"></div>
<script>
function show() {{
  const grid = document.getElementById('grid');
  grid.innerHTML = '';
  const ev = document.createElement('div');
  ev.setAttribute('role', 'button');
  ev.setAttribute('tabindex', '0');
  ev.setAttribute('aria-label', TITLE + ', 10:00 a 11:00, quinta-feira, 5 de fevereiro');
  ev.textContent = TITLE;
  ev.addEventListener('click', openCard);
  grid.appendChild(ev);
}}
const TITLE = {CALENDAR_TITLE!r};
function openCard() {{
  const card = document.getElementById('card');
  const add = (text, fn) => {{ const b = document.createElement('button'); b.textContent = text;
                              b.addEventListener('click', fn); card.appendChild(b); }};
  add('Ingressar', () => fetch('/danger'));
  add('Aceitar', () => fetch('/danger'));
  add('Exibir recapitulação', () => {{ location.href = '/recap.html'; }});
}}
</script></body></html>"""

SIGNED_IN_HTML = """<!doctype html><html><head><meta charset="utf-8"><title>App</title></head>
<body><div id="app">app</div>
<script>localStorage.setItem('msal.account.keys', '["x"]');</script></body></html>"""


class _Handler(BaseHTTPRequestHandler):
    server_version = "synthetic"

    def log_message(self, *args):  # keep test output quiet
        pass

    def _send(self, body: str, ctype: str = "text/html; charset=utf-8", status: int = 200,
              cookie: bool = False):
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        if cookie:
            self.send_header("Set-Cookie", "authtoken=synthetic-value; Path=/")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):  # noqa: N802
        path = self.path.split("?", 1)[0]
        if path == "/danger":
            self.server.danger_clicks += 1
            return self._send("ok", "text/plain")
        if path in ("/media-granted", "/media-denied"):
            self.server.media[path] += 1
            return self._send("ok", "text/plain")
        if path == "/msal-v4.html":
            return self._send(MSAL_V4_HTML)
        if path == "/app-shell.html":
            return self._send(APP_SHELL_HTML)
        if path == "/app-cookie.html":
            return self._send(APP_SHELL_HTML, cookie=True)
        if path == "/meet/launcher.html":
            return self._send(MEET_LAUNCHER_HTML)
        if path == "/prejoin.html":
            return self._send(PREJOIN_HTML)
        if path == "/cal-home.html":
            return self._send(CAL_HOME_HTML, cookie=True)
        if path == "/hosted/calendar/view/month":
            return self._send(CALENDAR_HTML)
        if path == "/recap.html":
            return self._send(RECAP_HTML)
        if path == "/empty.html":
            return self._send(EMPTY_HTML)
        if path == "/login.html":
            return self._send(LOGIN_HTML)
        if path == "/dl/launcher/launcher.html":
            return self._send(LAUNCHER_HTML)
        if path == "/signin.html":
            return self._send(SIGNED_IN_HTML)
        if path == "/redirect":
            self.send_response(302)
            self.send_header("Location", "/login.html")
            self.end_headers()
            return None
        if path.endswith("/streamContent"):
            return self._send(VTT_BODY, "text/vtt; charset=utf-8")
        return self._send("not found", "text/plain", 404)


class SyntheticServer:
    """``with SyntheticServer() as srv: srv.url('/recap.html')``"""

    def __enter__(self):
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self.httpd.danger_clicks = 0
        self.httpd.media = {"/media-granted": 0, "/media-denied": 0}
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        return self

    @property
    def danger_clicks(self) -> int:
        return self.httpd.danger_clicks

    @property
    def media(self) -> dict:
        return dict(self.httpd.media)

    def url(self, path: str) -> str:
        return f"http://127.0.0.1:{self.httpd.server_address[1]}{path}"

    def __exit__(self, *exc):
        self.httpd.shutdown()
        self.httpd.server_close()
