"""Masking for probe reports: keep shapes and counts, never meeting content.

Everything that leaves the page goes through these functions:

- :func:`mask_url` keeps the scheme, well-known Microsoft host names (tenant
  labels replaced by ``<tenant>``) and path segments from a fixed vocabulary of
  API/route words; every other segment becomes a typed placeholder
  (``<guid>``, ``<num>``, ``<id:len>``, ``<seg:len>``). Query values are replaced
  by their length, the fragment is dropped.
- :func:`safe_label` keeps only words from a vocabulary of interface words
  ("Baixar", "Transcrição"…); anything else (titles, names) becomes ``…``.
- :func:`safe_token` keeps developer identifiers (``data-tid`` values, CSS class
  tokens) only when they look like code, not like text or ids.
- :func:`find_leaks` scans a finished report for forbidden strings.
"""

from __future__ import annotations

import json
import re
import unicodedata
from typing import Any, Iterable, Optional
from urllib.parse import parse_qsl, urlsplit

MICROSOFT_SUFFIXES = (
    "teams.microsoft.com", "teams.live.com", "teams.cloud.microsoft", "cloud.microsoft",
    "microsoft.com", "microsoftonline.com", "sharepoint.com", "office.com", "office.net",
    "office365.com", "live.com", "microsoftstream.com", "skype.com", "msauth.net",
    "msftauth.net", "azureedge.net", "akamaized.net", "trafficmanager.net", "svc.ms",
    "windows.net", "msecnd.net", "aka.ms", "bing.com", "msocdn.com", "onenote.com",
    "outlook.com", "events.data.microsoft.com", "statics.teams.cdn.office.net",
    "static.microsoft", "onecdn.static.microsoft",
)
# First labels that are services, not tenants.
KNOWN_HOST_LABELS = {
    "teams", "login", "www", "statics", "res", "graph", "substrate", "outlook", "web",
    "admin", "aadcdn", "aadcdnoriginwus2", "lgincdn", "logincdn", "account", "accounts",
    "api", "config", "presence", "trouter", "go", "browser", "pipe", "mobile", "eu",
    "us", "emea", "apac", "nam", "teams-events", "events", "self", "js", "s", "c",
    "stream", "media", "secure", "spoppe", "spo", "loki", "augloop", "ic3", "edge",
    "cdn", "static", "assets", "img", "images", "autologon", "device", "enterpriseregistration",
    "authorize", "officeapps", "officehome", "portal", "my", "msit", "ssl", "fs", "noc",
    "ecs", "ecsdata", "ecsapi", "tb", "uis", "msgapi", "notifications", "amer", "amer-1",
    "public", "onecdn",
}
# Route/API words safe to keep in paths (lower-case comparison).
PATH_VOCABULARY = {
    "_api", "_layouts", "_vti_bin", "15", "16", "v1", "v1.0", "v2", "v2.0", "v2.1", "beta",
    "api", "apis", "drives", "drive", "items", "item", "media", "transcripts", "transcript",
    "streamcontent", "content", "contents", "recap", "recaps", "meetings", "meeting",
    "onlinemeetings", "recordings", "recording", "stream.aspx", "stream", "personal", "sites",
    "documents", "shared documents", "l", "meetup-join", "meetingrecap", "_#", "v2meeting",
    "chat", "chats", "conversations", "threads", "messages", "users", "me", "ui",
    "callrecordings", "captions", "caption", "vtt", "docx", "download", "downloadurl",
    "thumbnails", "thumbnail", "children", "root", "list", "lists", "files", "file",
    "metadata", "properties", "webvtt", "json", "transcriptcontent", "streamingmanifest",
    "manifest", "videomanifest", "playback", "player", "embed", "watch", "video", "videos",
    "common", "oauth2", "authorize", "token", "login", "logout", "kmsi", "reprocess",
    "sso", "v1.0/me", "csa", "mt", "amer", "emea", "apac", "tb", "v3", "v4", "batch",
    "$batch", "graphql", "notes", "ainotes", "insights", "intelligentrecap", "meetinginsights",
    "calendar", "calendarview", "events", "event", "people", "photo", "profile", "tenant",
    "tenants", "settings", "config", "configuration", "auth", "uri", "redirect", "go",
    "index.html", "index", "app", "apps", "static", "assets", "js", "css", "fonts",
    "v2.0/authorize", "favicon.ico", "manifest.json", "sw.js", "hashedassets",
    "dl", "launcher", "launcher.html", "meetingrecap", "v2", "_#", "meet", "calendar",
    "calendarv2", "meetingdetails", "meetingchat", "recordings", "hosted", "view", "month",
    "week", "day", "workweek", "_api_cached", "cdnmedia", "streamembed.aspx", "xplatplugins.aspx",
}
_GUID = re.compile(r"^\{?[0-9a-fA-F]{8}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{12}\}?$")
_NUM = re.compile(r"^\d+$")
_VERSION = re.compile(r"^v\d+(\.\d+)?$", re.IGNORECASE)
_ASSET = re.compile(r"^[a-z][a-z0-9_-]{0,40}\.(js|css|woff2?|png|svg|ico|json|map|html)$")
_CODE_TOKEN = re.compile(r"^[a-zA-Z][a-zA-Z0-9]*(?:[-_][a-zA-Z0-9]+)*$")
_PARAM_NAME = re.compile(r"^[\w$.\-\[\]]{1,32}$")

UI_WORDS = {
    # pt-BR
    "baixar", "download", "transcrição", "transcricao", "transcrições", "transcrever",
    "recapitulação", "recapitulacao", "resumo", "gravação", "gravacao", "gravações",
    "anotações", "anotacoes", "notas", "conteúdo", "conteudo", "arquivos", "arquivo",
    "detalhes", "legendas", "legenda", "capítulos", "capitulos", "menções", "mencoes",
    "chat", "participantes", "falantes", "abrir", "fechar", "mais", "opções", "opcoes",
    "mostrar", "ocultar", "exibir", "pesquisar", "buscar", "reproduzir", "pausar", "como",
    "de", "do", "da", "dos", "das", "em", "para", "e", "o", "a", "os", "as", "no", "na",
    "ia", "inteligente", "copiar", "link", "compartilhar", "editar", "excluir", "idioma",
    "carimbos", "data/hora", "hora", "horário", "horario", "data", "reunião", "reuniao",
    "organizador", "organizadora", "título", "titulo", "início", "inicio", "fim",
    "duração", "duracao", "vídeo", "video", "ações", "acoes", "configurações", "tarefas",
    # en
    "transcript", "transcripts", "recap", "summary", "recording", "recordings", "notes",
    "content", "files", "file", "details", "captions", "chapters", "mentions", "speakers",
    "participants", "open", "close", "more", "options", "show", "hide", "view", "search",
    "play", "pause", "as", "of", "the", "for", "and", "to", "in", "ai", "intelligent",
    "copy", "share", "edit", "delete", "language", "timestamps", "time", "date", "meeting",
    "organizer", "title", "start", "end", "duration", "actions", "settings", "tasks",
    ".vtt", ".docx", "vtt", "docx", "word", "webvtt", "(.vtt)", "(.docx)", "...", "…", "tab",
}


# ── hosts and URLs ───────────────────────────────────────────────
def mask_host(host: Optional[str]) -> str:
    if not host:
        return ""
    host = host.lower().rstrip(".")
    if host in ("localhost", "127.0.0.1", "::1", "[::1]"):
        return "<local>"
    for suffix in sorted(MICROSOFT_SUFFIXES, key=len, reverse=True):
        if host == suffix:
            return host
        if host.endswith("." + suffix):
            labels = host[: -len(suffix) - 1].split(".")
            out = []
            for label in labels:
                if label in KNOWN_HOST_LABELS:
                    out.append(label)
                elif label.endswith("-my") or label.endswith("-files"):
                    out.append("<tenant>-" + label.rsplit("-", 1)[1])
                else:
                    out.append("<tenant>" if suffix in ("sharepoint.com", "office.com",
                                                        "office365.com", "microsoftstream.com")
                               or not out else "<x>")
            return ".".join(out + [suffix])
    return "<other-domain>"


def mask_segment(seg: str) -> str:
    if seg == "":
        return ""
    low = seg.lower()
    if low in PATH_VOCABULARY or _VERSION.match(seg):
        return seg
    if _GUID.match(seg):
        return "<guid>"
    if _NUM.match(seg):
        return "<num>"
    if _ASSET.match(low) and len(seg) <= 24:
        return seg
    if seg.startswith("b!") or re.match(r"^[A-Za-z0-9+/=_-]{16,}$", seg):
        return f"<id:{len(seg)}>"
    m = re.match(r"^([a-z]+)\((.*)\)$", seg, re.IGNORECASE)  # odata-style: items('x')
    if m and m.group(1).lower() in PATH_VOCABULARY:
        return f"{m.group(1)}(<id:{len(m.group(2))}>)"
    return f"<seg:{len(seg)}>"


def mask_url(url: Optional[str]) -> str:
    """Shape of ``url`` safe to store (see module docstring)."""
    if not url:
        return ""
    if url.startswith(("about:", "data:", "blob:", "chrome:", "chrome-error:")):
        return url.split(":", 1)[0] + ":…"
    try:
        parts = urlsplit(url)
    except ValueError:
        return "<url-inválida>"
    path = "/".join(mask_segment(s) for s in parts.path.split("/"))
    query = ""
    if parts.query:
        items = []
        for name, value in parse_qsl(parts.query, keep_blank_values=True):
            name = name if _PARAM_NAME.match(name) else "<param>"
            items.append(f"{name}=<{len(value)}>")
        query = "?" + "&".join(items)
    return f"{parts.scheme}://{mask_host(parts.hostname)}{path}{query}"


def is_transcript_hypothesis(url: str) -> bool:
    """``…/_api/v2.1/drives/<id>/items/<id>/media/transcripts/<id>/streamContent``."""
    path = urlsplit(url).path.lower()
    return "/media/transcripts/" in path and path.rstrip("/").endswith("/streamcontent")


TRANSCRIPT_URL_HINT = re.compile(
    r"transcript|caption|\.vtt|webvtt|streamcontent|/recap|meetingrecap|subtitle", re.IGNORECASE)


def looks_like_transcript_request(url: str, content_type: Optional[str]) -> bool:
    ct = (content_type or "").lower()
    return bool(TRANSCRIPT_URL_HINT.search(urlsplit(url).path)) or "text/vtt" in ct


# ── labels and tokens ────────────────────────────────────────────
def _norm_word(w: str) -> str:
    return unicodedata.normalize("NFC", w).lower().strip(":;,!?\"'()[]")


def safe_label(text: Optional[str], max_words: int = 12) -> dict[str, Any]:
    """Keep interface words only. Returns ``{"text": "Baixar …", "masked_words": n}``."""
    if not text:
        return {"text": "", "masked_words": 0}
    words = re.split(r"\s+", text.strip())
    out: list[str] = []
    masked = 0
    for w in words[:max_words]:
        if _norm_word(w) in UI_WORDS:
            out.append(_norm_word(w))
        else:
            masked += 1
            if not out or out[-1] != "…":
                out.append("…")
    if len(words) > max_words:
        masked += len(words) - max_words
        if out[-1:] != ["…"]:
            out.append("…")
    return {"text": " ".join(out), "masked_words": masked}


def safe_token(token: Optional[str]) -> Optional[str]:
    """A ``data-tid``/class/role token if it looks like code, else a placeholder."""
    if not token:
        return token
    if len(token) <= 64 and _CODE_TOKEN.match(token) and sum(c.isdigit() for c in token) < 4:
        parts = re.split(r"[-_]", token)
        if not any(len(p) >= 6 and any(c.isdigit() for c in p) for p in parts):
            return token
    return f"<token:{len(token)}>"


# ── final check ──────────────────────────────────────────────────
def _strings(obj: Any) -> Iterable[str]:
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            yield str(k)
            yield from _strings(v)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            yield from _strings(v)


def find_leaks(report: Any, forbidden: Iterable[str]) -> list[str]:
    """Forbidden strings (case-insensitive) found anywhere in ``report``."""
    blob = json.dumps(report, ensure_ascii=False).lower()
    blob_nfc = unicodedata.normalize("NFC", blob)
    found = []
    for f in forbidden:
        f2 = unicodedata.normalize("NFC", f.lower())
        if f2 and (f2 in blob_nfc):
            found.append(f)
    return found
