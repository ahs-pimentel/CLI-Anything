"""``meeting probe``: read-only structural report of a Teams meeting/recap/recording page.

What the probe does on the page:

1. opens the link in the dedicated profile and waits for it to settle;
2. records every response (method, host, masked path, content type, size);
3. scans every frame's DOM for tabs, download controls, transcript panels and
   meeting metadata, returning **shapes and counts only** (tag, role,
   ``data-tid``, class tokens, attribute names, text lengths);
4. clicks the "Transcript"/"Transcrição" tab if there is one and it is not
   selected, then scans again.

The only other click is on Teams' "open in the app" page (``/dl/launcher/``):
"Use the web app instead" / "Usar o aplicativo Web", which just navigates
(``--no-continue-in-browser`` turns it off).

It never starts/stops recording or transcription, sends messages, changes
settings or downloads files (downloads are refused by the browser context).
Raw text read from the page (button and tab labels) is reduced by
:func:`masking.safe_label` before it reaches the report; utterance text, names,
titles and full identifiers never leave the page script.
"""

from __future__ import annotations

import json
import os
import re
import time
from collections import Counter
from datetime import datetime
from typing import Any, Optional
from urllib.parse import urlsplit

from cli_anything.teams.browser import chrome, masking
from cli_anything.teams.browser.auth import read_context
from cli_anything.teams.core import secure_fs, session

REPORT_SCHEMA = "cli-anything-teams/probe"
REPORT_VERSION = 1
TRANSCRIPT_TAB = re.compile(r"transcri", re.IGNORECASE)

SCAN_JS = r"""
() => {
  const TIME = /^\s*\d{1,2}:\d{2}(:\d{2})?\s*$/;
  const DATE = /\b\d{1,2}\/\d{1,2}\/\d{2,4}\b|\b\d{4}-\d{2}-\d{2}\b|\b\d{1,2} de [a-zà-ú]+\b|\b(jan|feb|fev|mar|apr|abr|may|mai|jun|jul|aug|ago|sep|set|oct|out|nov|dec|dez)[a-z]*\.? \d{1,2}\b/i;
  const tid = el => el.getAttribute('data-tid') || el.getAttribute('data-testid') || null;
  const shape = el => ({
    tag: el.tagName.toLowerCase(),
    role: el.getAttribute('role'),
    tid: tid(el),
    id: el.id || null,
    classes: Array.from(el.classList).slice(0, 4),
    attrs: Array.from(el.attributes).map(a => a.name)
            .filter(n => n !== 'class' && n !== 'style').slice(0, 15),
  });
  const label = el => ((el.getAttribute('aria-label') || el.getAttribute('title') ||
                        el.innerText || el.textContent || '').trim()).slice(0, 200);
  const words = t => (t.trim() ? t.trim().split(/\s+/).length : 0);
  const visible = el => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const leaves = root => Array.from(root.querySelectorAll('*'))
      .filter(e => e.children.length === 0 && (e.textContent || '').trim()).slice(0, 15);
  const kindOf = t => {
    t = t.trim();
    if (TIME.test(t)) return 'time';
    const w = t.split(/\s+/);
    if (w.length <= 5 && t.length < 60 && w.every(x => /^[A-ZÀ-Ý]/.test(x))) return 'name_like';
    if (w.length >= 3) return 'text';
    return 'other';
  };

  const tabs = Array.from(document.querySelectorAll('[role=tab]')).slice(0, 30).map(el => ({
    shape: shape(el), label_raw: label(el),
    selected: el.getAttribute('aria-selected') === 'true', visible: visible(el)}));

  const ctrlSel = 'button, a, [role=button], [role=menuitem], [role=link]';
  const downloads = Array.from(document.querySelectorAll(ctrlSel)).filter(el =>
      /download|baixar|\.vtt|\.docx/i.test(label(el)) || /download/i.test(tid(el) || '') ||
      el.hasAttribute('download')).slice(0, 20).map(el => ({
    shape: shape(el), label_raw: label(el),
    disabled: !!el.disabled || el.getAttribute('aria-disabled') === 'true',
    visible: visible(el),
    href_raw: (el.tagName === 'A' && el.getAttribute('href')) ? el.href : null}));
  const moreOptions = Array.from(document.querySelectorAll(ctrlSel)).filter(el =>
      /more options|mais opções|more actions|mais ações/i.test(label(el))).length;

  const roleSel = '[role=list],[role=grid],[role=log],[role=feed],[role=listbox],[role=table],[role=treegrid]';
  const cands = new Set(Array.from(document.querySelectorAll(roleSel)));
  Array.from(document.querySelectorAll('*')).forEach(el => {
    const hay = [tid(el), el.id, el.className && el.className.baseVal === undefined ? el.className : '',
                 el.getAttribute('aria-label')].join(' ');
    if (/transcri/i.test(hay)) cands.add(el);
  });
  const panels = Array.from(cands).slice(0, 40).map(c => {
    let items = Array.from(c.querySelectorAll('[role=listitem],[role=row],[role=article],[role=option]'));
    const itemsBy = items.length ? 'role' : 'children';
    if (!items.length) items = Array.from(c.children);
    const allLeaves = Array.from(c.querySelectorAll('*')).filter(e => e.children.length === 0);
    const timeCount = allLeaves.filter(e => TIME.test(e.textContent || '')).length;
    let setsize = 0, posinset = false;
    c.querySelectorAll('[aria-setsize],[aria-posinset],[aria-rowcount]').forEach(e => {
      setsize = Math.max(setsize, parseInt(e.getAttribute('aria-setsize') || e.getAttribute('aria-rowcount') || '0') || 0);
      if (e.hasAttribute('aria-posinset') || e.hasAttribute('aria-rowindex')) posinset = true;
    });
    if (c.hasAttribute('aria-rowcount')) setsize = Math.max(setsize, parseInt(c.getAttribute('aria-rowcount')) || 0);
    const positioned = items.filter(i => /absolute|translate/i.test(i.getAttribute('style') || '')).length;
    const spacers = Array.from(c.children).filter(ch =>
        /height\s*:/i.test(ch.getAttribute('style') || '') && !(ch.textContent || '').trim()).length;
    const classHint = /virtual|ms-List|ReactVirtualized|List-page|scroll/i.test(
        Array.from(c.querySelectorAll('*')).slice(0, 200).map(e => typeof e.className === 'string' ? e.className : '').join(' ') +
        ' ' + (typeof c.className === 'string' ? c.className : ''));
    const withText = items.filter(i => words(i.textContent || '') >= 3);
    const sample = withText.slice(0, 3).map(i => ({
      shape: shape(i),
      aria_label_present: i.hasAttribute('aria-label'),
      aria_label_has_time: /\d{1,2}:\d{2}/.test(i.getAttribute('aria-label') || ''),
      leaves: leaves(i).map(l => {
        const t = (l.textContent || '').trim();
        return {shape: shape(l), kind: kindOf(t), text_length: t.length, word_count: words(t)};
      }),
    }));
    return {
      shape: shape(c), items_in_dom: items.length, items_by: itemsBy, items_with_text: withText.length,
      time_leaves: timeCount, declared_size: setsize, posinset_present: posinset,
      positioned_items: positioned, spacer_children: spacers, class_hint_virtual: classHint,
      scroll_height: c.scrollHeight, client_height: c.clientHeight, visible: visible(c),
      sample: sample,
    };
  });

  const timeEls = Array.from(document.querySelectorAll('time'));
  const dateLeaves = Array.from(document.querySelectorAll('body *'))
      .filter(e => e.children.length === 0 && DATE.test((e.textContent || '').trim()) &&
                   (e.textContent || '').trim().length < 80);
  const organizer = Array.from(document.querySelectorAll('body *')).filter(e => {
      const t = (e.getAttribute('aria-label') || (e.children.length === 0 ? e.textContent : '') || '').trim();
      return t.length < 120 && /organizer|organizador|organizado por|organized by/i.test(t);
  });
  const headings = Array.from(document.querySelectorAll('h1,h2,[role=heading]'));
  const metadata = {
    document_title_present: !!(document.title || '').trim(),
    document_title_length: (document.title || '').trim().length,
    time_elements: timeEls.length,
    time_elements_with_datetime: timeEls.filter(t => t.hasAttribute('datetime')).length,
    time_element_shapes: timeEls.slice(0, 3).map(shape),
    date_like_texts: dateLeaves.length,
    date_like_shapes: dateLeaves.slice(0, 3).map(shape),
    organizer_hints: organizer.length,
    organizer_shapes: organizer.slice(0, 3).map(shape),
    headings: headings.length,
    heading_shapes: headings.slice(0, 3).map(shape),
    meta_names: Array.from(document.querySelectorAll('meta[name],meta[property]'))
        .map(m => m.getAttribute('name') || m.getAttribute('property')).slice(0, 30),
  };
  return {tabs, downloads, more_options: moreOptions, panels, metadata,
          iframes: document.querySelectorAll('iframe').length};
}
"""


# ── masking of the raw scan ──────────────────────────────────────
def _mask_shape(sh: dict[str, Any]) -> dict[str, Any]:
    return {
        "tag": sh.get("tag"),
        "role": masking.safe_token(sh.get("role")),
        "data_tid": masking.safe_token(sh.get("tid")),
        "id": masking.safe_token(sh.get("id")),
        "classes": [masking.safe_token(c) for c in sh.get("classes", [])],
        "attributes": [masking.safe_token(a) for a in sh.get("attrs", [])],
    }


def _virtualized(p: dict[str, Any]) -> dict[str, Any]:
    signals = {
        "declared_size_exceeds_dom": bool(p["declared_size"] and p["declared_size"] > p["items_in_dom"]),
        "absolutely_positioned_items": p["positioned_items"] > 0,
        "spacer_children": p["spacer_children"] > 0,
        "virtual_class_names": bool(p["class_hint_virtual"]),
        "posinset_attributes": bool(p["posinset_present"]),
    }
    strong = signals["declared_size_exceeds_dom"] or signals["absolutely_positioned_items"] \
        or signals["spacer_children"]
    return {"likely": bool(strong), "signals": signals}


def mask_scan(raw: dict[str, Any]) -> dict[str, Any]:
    """Turn one frame's raw scan into report data (no page text survives)."""
    tabs = [{"shape": _mask_shape(t["shape"]), "label": masking.safe_label(t["label_raw"]),
             "selected": t["selected"], "visible": t["visible"],
             "is_transcript_tab": bool(TRANSCRIPT_TAB.search(t["label_raw"] or ""))}
            for t in raw.get("tabs", [])]
    downloads = [{"shape": _mask_shape(d["shape"]), "label": masking.safe_label(d["label_raw"]),
                  "enabled": not d["disabled"], "visible": d["visible"],
                  "mentions_transcript": bool(TRANSCRIPT_TAB.search(d["label_raw"] or "")
                                              or re.search(r"\.(vtt|docx)\b", d["label_raw"] or "", re.I)
                                              or re.search(r"transcri", d["shape"].get("tid") or "", re.I)),
                  "href_shape": masking.mask_url(d["href_raw"]) if d.get("href_raw") else None}
                 for d in raw.get("downloads", [])]
    panels = []
    for p in raw.get("panels", []):
        if not (p["items_with_text"] or p["time_leaves"] or "transcri" in json.dumps(p["shape"]).lower()):
            continue
        panels.append({
            "shape": _mask_shape(p["shape"]),
            "visible": p["visible"],
            "items_in_dom": p["items_in_dom"],
            "items_found_by": p["items_by"],
            "items_with_text": p["items_with_text"],
            "time_like_leaves": p["time_leaves"],
            "declared_size": p["declared_size"] or None,
            "virtualization": _virtualized(p),
            "scroll": {"scroll_height": p["scroll_height"], "client_height": p["client_height"]},
            "item_samples": [{
                "shape": _mask_shape(s["shape"]),
                "aria_label_present": s["aria_label_present"],
                "aria_label_has_time": s["aria_label_has_time"],
                "leaves": [{"shape": _mask_shape(l["shape"]), "kind": l["kind"],
                            "text_length": l["text_length"], "word_count": l["word_count"]}
                           for l in s["leaves"]],
            } for s in p["sample"]],
        })
    panels.sort(key=lambda p: (p["time_like_leaves"], p["items_with_text"]), reverse=True)
    md = raw.get("metadata", {})
    metadata = {
        "document_title": {"present": md.get("document_title_present", False),
                           "length": md.get("document_title_length", 0)},
        "time_elements": {"count": md.get("time_elements", 0),
                          "with_datetime_attribute": md.get("time_elements_with_datetime", 0),
                          "where": [_mask_shape(s) for s in md.get("time_element_shapes", [])]},
        "date_like_texts": {"count": md.get("date_like_texts", 0),
                            "where": [_mask_shape(s) for s in md.get("date_like_shapes", [])]},
        "organizer_hints": {"count": md.get("organizer_hints", 0),
                            "where": [_mask_shape(s) for s in md.get("organizer_shapes", [])]},
        "headings": {"count": md.get("headings", 0),
                     "where": [_mask_shape(s) for s in md.get("heading_shapes", [])]},
        "meta_tag_names": [masking.safe_token(n) for n in md.get("meta_names", [])],
    }
    return {"tabs": tabs, "download_controls": downloads, "more_options_buttons": raw.get("more_options", 0),
            "transcript_panels": panels[:5], "metadata": metadata, "iframes": raw.get("iframes", 0)}


# ── network capture ──────────────────────────────────────────────
class NetworkLog:
    """Counts every response and keeps transcript-looking ones for a size check."""

    def __init__(self) -> None:
        self.total = 0
        self.by_domain: Counter = Counter()
        self.candidates: list[Any] = []

    def on_response(self, response) -> None:
        self.total += 1
        url = response.url
        self.by_domain[masking.mask_host(urlsplit(url).hostname)] += 1
        try:
            ctype = response.headers.get("content-type", "")
        except Exception:
            ctype = ""
        if masking.looks_like_transcript_request(url, ctype) and len(self.candidates) < 50:
            self.candidates.append(response)

    @staticmethod
    def describe(response) -> dict[str, Any]:
        req = response.request
        headers = {}
        try:
            headers = response.headers
        except Exception:
            pass
        item: dict[str, Any] = {
            "method": req.method,
            "url_shape": masking.mask_url(response.url),
            "resource_type": req.resource_type,
            "status": response.status,
            "content_type": (headers.get("content-type") or "").split(";")[0] or None,
            "content_length_header": int(headers["content-length"])
            if headers.get("content-length", "").isdigit() else None,
            "matches_media_transcripts_hypothesis": masking.is_transcript_hypothesis(response.url),
            "body_size": None,
            "body_kind": "unread",
            "json_top_level_keys": None,
        }
        try:
            body = response.body()
        except Exception:
            return item
        item["body_size"] = len(body)
        head = body[:64].lstrip(b"\xef\xbb\xbf").lstrip()
        try:
            body[:4096].decode("utf-8")
            is_text = True
        except UnicodeDecodeError:
            is_text = len(body) > 4096 and _decodes_until_cut(body[:4096])
        if not is_text:
            # Seen on SharePoint ".../cdnmedia/transcripts?...&kid=...": opaque bytes, not
            # UTF-8/gzip/zlib/brotli -> encrypted for the player.
            item["body_kind"] = "binary_or_encrypted"
            return item
        if head.startswith(b"WEBVTT"):
            item["body_kind"] = "webvtt"
        elif head[:1] in (b"{", b"["):
            item["body_kind"] = "json"
            try:
                data = json.loads(body.decode("utf-8"))
                if isinstance(data, dict):
                    item["json_top_level_keys"] = [masking.safe_token(k) for k in list(data)[:30]]
                else:
                    item["json_top_level_keys"] = [f"<list:{len(data)}>"]
            except (ValueError, UnicodeDecodeError):
                item["body_kind"] = "json_invalid"
        elif head.startswith(b"<"):
            item["body_kind"] = "markup"
        else:
            item["body_kind"] = "other"
        return item


def _decodes_until_cut(chunk: bytes) -> bool:
    """UTF-8 text cut in the middle of a multi-byte character still counts as text."""
    try:
        chunk[:-3].decode("utf-8")
        return True
    except UnicodeDecodeError:
        return False


# ── report ───────────────────────────────────────────────────────
def default_report_path() -> str:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    return os.path.join(session.state_dir(), "probe", f"{stamp}.json")


def validate_link(url: str) -> None:
    parts = urlsplit(url)
    local = parts.hostname in ("127.0.0.1", "localhost", "::1")
    if parts.scheme != "https" and not (parts.scheme == "http" and local):
        raise chrome.BrowserError("informe um link https do Teams, do Stream ou do SharePoint")


def _scan_frames(page) -> list[dict[str, Any]]:
    frames = []
    for frame in page.frames:
        try:
            raw = frame.evaluate(SCAN_JS)
        except Exception as exc:
            frames.append({"url_shape": masking.mask_url(frame.url), "error": type(exc).__name__})
            continue
        frames.append({"url_shape": masking.mask_url(frame.url),
                       "is_main": frame == page.main_frame, **mask_scan(raw)})
    return frames


def _click_transcript_tab(page) -> dict[str, Any]:
    for frame in page.frames:
        try:
            tabs = frame.get_by_role("tab", name=TRANSCRIPT_TAB)
            if tabs.count() == 0:
                continue
            tab = tabs.first
            label = masking.safe_label(tab.get_attribute("aria-label") or tab.inner_text(timeout=2000))
            if tab.get_attribute("aria-selected") == "true":
                return {"found": True, "clicked": False, "already_selected": True, "label": label}
            guarded_click(tab, "transcript_tab")
            return {"found": True, "clicked": True, "already_selected": False, "label": label}
        except Exception as exc:
            return {"found": True, "clicked": False, "error": type(exc).__name__}
    return {"found": False, "clicked": False}


# Controls the probe must never press: joining a meeting, devices, recording,
# transcription, messages, invitations, calendar edits, downloads of the app.
FORBIDDEN_CONTROL = re.compile(
    r"join|ingressar|participar|entrar agora|entrar na reuni|"
    r"camera|câmera|camara|microphone|microfone|audio|áudio|allow|permitir|"
    r"start record|stop record|iniciar grava|parar grava|gravar|start transcri|stop transcri|"
    r"iniciar transcri|parar transcri|"
    r"send|enviar|reply|responder|accept|aceitar|decline|recusar|tentative|provisório|"
    r"delete|excluir|cancel|cancelar|edit|editar|new meeting|nova reuni|schedule|agendar|"
    r"baixar o aplicativo|download the app|get the app|iniciar agora|launch now|open teams|abrir o teams",
    re.IGNORECASE)

# Deny camera/microphone from the page side too (the pre-join screen asks for them).
NO_MEDIA_INIT_SCRIPT = r"""
(() => {
  // Outlook web (the Teams calendar frame) stops rendering events when this runs
  // there; meetings are never joined from that frame, so it is skipped.
  if (/(^|\.)outlook\.(office|office365|live)\.com$/i.test(location.hostname)) return;
  const deny = () => Promise.reject(new DOMException('blocked by cli-anything-teams probe', 'NotAllowedError'));
  // Configurable and writable on purpose: a non-configurable property broke the
  // Outlook calendar frame (no events rendered). Chrome also runs with
  // --deny-permission-prompts, so a page that replaces this still gets no device.
  try {
    if (navigator.mediaDevices) {
      Object.defineProperty(navigator.mediaDevices, 'getUserMedia', {value: deny, configurable: true, writable: true});
      Object.defineProperty(navigator.mediaDevices, 'getDisplayMedia', {value: deny, configurable: true, writable: true});
    }
  } catch (e) {}
})();
"""

PREJOIN_JS = r"""
() => Array.from(document.querySelectorAll('button, [role=button]')).some(el =>
  /join now|ingressar agora|participar agora|entrar agora/i.test(
    (el.innerText || el.getAttribute('aria-label') || '').trim()))
"""


class GuardError(Exception):
    """The probe was about to press a forbidden control."""


def _label_of(locator) -> str:
    """Visible text AND accessible label, both checked by the guard.

    On a ``/meet/`` link the launcher's "Continuar neste navegador" button has the
    accessible label "Ingressar na reunião deste navegador": the text alone would
    hide that it starts the join flow.
    """
    parts = []
    for getter in (lambda: locator.inner_text(timeout=2000), lambda: locator.get_attribute("aria-label"),
                   lambda: locator.get_attribute("title")):
        try:
            v = getter()
        except Exception:
            v = None
        if v:
            parts.append(v.strip())
    return " | ".join(parts)


def guarded_click(locator, purpose: str) -> None:
    """Click only if the control's label is not a forbidden action."""
    label = _label_of(locator)
    if FORBIDDEN_CONTROL.search(label) or (purpose == "launcher" and not LAUNCHER_BUTTON.search(label)) \
            or (purpose == "transcript_tab" and not TRANSCRIPT_TAB.search(label)):
        raise GuardError(f"clique bloqueado ({purpose}): o controle parece uma ação proibida")
    locator.click(timeout=5000)


LAUNCHER_BUTTON = re.compile(
    r"continue on this browser|continuar neste navegador|use the web app|usar o aplicativo web",
    re.IGNORECASE)


def _continue_in_browser(page) -> dict[str, Any]:
    """On the "open in the app" page, choose the web app (navigation only).

    Refused when the control's text or accessible label says it joins a meeting.
    """
    loc = page.locator("button, a, [role=button], [role=link]").filter(has_text=LAUNCHER_BUTTON)
    try:
        if not loc.count():
            return {"clicked": False, "control_found": False}
        guarded_click(loc.first, "launcher")
        return {"clicked": True, "control_found": True}
    except GuardError:
        return {"clicked": False, "control_found": True, "blocked_by_guard": True,
                "reason": "o botão do navegador inicia o ingresso na reunião (rótulo acessível); "
                          "a sonda não entra em reuniões"}
    except Exception as exc:
        return {"clicked": False, "control_found": True, "error": type(exc).__name__}


def summarize(frames: list[dict[str, Any]], net: list[dict[str, Any]]) -> dict[str, Any]:
    all_downloads = [d for f in frames for d in f.get("download_controls", [])]
    downloads = [d for d in all_downloads if d["mentions_transcript"]]
    panels = [p for f in frames for p in f.get("transcript_panels", [])]
    best = max(panels, key=lambda p: (p["time_like_leaves"], p["items_with_text"]), default=None)
    md = [f.get("metadata", {}) for f in frames if "metadata" in f]

    def any_md(key, sub="count"):
        return any((m.get(key) or {}).get(sub) for m in md)

    return {
        "download_control": {
            "present": bool(downloads),
            "enabled": any(d["enabled"] for d in downloads),
            "labels": sorted({d["label"]["text"] for d in downloads}),
            "other_download_controls": len(all_downloads) - len(downloads),
        },
        "transcript_panel": None if best is None else {
            "present": True,
            "utterances_loaded": best["items_with_text"],
            "declared_total": best["declared_size"],
            "virtualized": best["virtualization"]["likely"],
            "time_like_leaves": best["time_like_leaves"],
            "container": best["shape"],
            "item": best["item_samples"][0]["shape"] if best["item_samples"] else None,
            "leaf_kinds": sorted({l["kind"] for s in best["item_samples"] for l in s["leaves"]}),
        },
        "metadata_available": {
            "document_title": any((m.get("document_title") or {}).get("present") for m in md),
            "time_element": any_md("time_elements"),
            "time_with_datetime_attribute": any_md("time_elements", "with_datetime_attribute"),
            "date_like_text": any_md("date_like_texts"),
            "organizer_hint": any_md("organizer_hints"),
            "headings": any_md("headings"),
        },
        "transcript_requests": len(net),
        "media_transcripts_hypothesis": {
            "seen": any(n["matches_media_transcripts_hypothesis"] for n in net),
            "count": sum(n["matches_media_transcripts_hypothesis"] for n in net),
            "webvtt_bodies": sum(n["matches_media_transcripts_hypothesis"] and n["body_kind"] == "webvtt"
                                 for n in net),
        },
    }


def run_probe(link: str, *, output: Optional[str] = None, wait: float = 20.0,
              headless: bool = False, open_transcript: bool = True,
              continue_in_browser: bool = True,
              profile: Optional[str] = None) -> dict[str, Any]:
    """Open ``link`` in the dedicated profile and write the structural report."""
    validate_link(link)
    netlog = NetworkLog()
    nav_chain: list[str] = []
    started = time.monotonic()
    with chrome.open_context(headless=headless, profile=profile,
                             extra_args=["--deny-permission-prompts"]) as ctx:
        ctx.add_init_script(NO_MEDIA_INIT_SCRIPT)
        ctx.on("response", netlog.on_response)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.on("framenavigated", lambda fr: nav_chain.append(masking.mask_url(fr.url))
                if fr == page.main_frame else None)
        load_error = None
        try:
            page.goto(link, wait_until="domcontentloaded", timeout=60000)
        except Exception as exc:
            load_error = type(exc).__name__
        page.wait_for_timeout(int(wait * 1000))
        reading = read_context(ctx)
        launcher = {"seen": bool(reading["signals"].get("launcher")), "clicked": False}
        if launcher["seen"] and continue_in_browser:
            launcher.update(_continue_in_browser(page))
            if launcher.get("clicked"):
                page.wait_for_timeout(int(wait * 1000))
                reading = read_context(ctx)
        state = reading["state"]
        try:
            prejoin = bool(page.evaluate(PREJOIN_JS))
        except Exception:
            prejoin = False
        frames_before = _scan_frames(page)
        tab = {"found": False, "clicked": False}
        frames_after = None
        if prejoin:
            tab["skipped"] = "tela de pré-entrada da reunião: nenhuma interação"
        elif open_transcript and state != "signed_out":
            tab = _click_transcript_tab(page)
            if tab.get("clicked"):
                page.wait_for_timeout(int(min(max(wait / 2, 3), 15) * 1000))
                frames_after = _scan_frames(page)
        final_url = page.url
        net = [NetworkLog.describe(r) for r in netlog.candidates]
    frames = frames_after or frames_before
    report = {
        "schema": REPORT_SCHEMA,
        "version": REPORT_VERSION,
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "elapsed_seconds": round(time.monotonic() - started, 1),
        "input": {"url_shape": masking.mask_url(link)},
        "session": state,
        "load_error": load_error,
        "launcher_interstitial": launcher,
        "prejoin_screen": prejoin,
        "page_kind": reading["kind"],
        "navigation": {
            "main_frame_urls": list(dict.fromkeys(nav_chain))[:20],
            "final_url_shape": masking.mask_url(final_url),
            "final_host": masking.mask_host(urlsplit(final_url).hostname),
        },
        "transcript_tab": tab,
        "summary": summarize(frames, net),
        "frames": frames,
        "frames_before_tab_click": frames_before if frames_after else None,
        "network": {
            "responses": netlog.total,
            "by_domain": dict(netlog.by_domain.most_common(30)),
            "transcript_candidates": net,
        },
        "privacy": "estrutura apenas: sem texto de falas, nomes, títulos, ids completos, cookies ou tokens",
    }
    path = output or default_report_path()
    write_report(report, path)
    report["report_path"] = os.path.abspath(path)
    return report


def write_report(report: dict[str, Any], path: str) -> str:
    path = os.path.abspath(path)
    root = session.state_dir()
    if secure_fs.is_inside(path, root):
        session.secure_state_dir(create=True)
        secure_fs.private_parent(path, root)
    else:
        os.makedirs(os.path.dirname(path), exist_ok=True)
    with secure_fs.open_private(path) as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
        f.write("\n")
    return path


# ── calendar mode ────────────────────────────────────────────────
CALENDAR_APP_TID = "ef56c0de-36fc-4ef8-b417-3d82ba9d073c"   # Teams calendar app id (app bar data-tid)
CALENDAR_BUTTON = re.compile(r"^(calendário|calendario|calendar)$", re.IGNORECASE)
PREVIOUS_BUTTON = re.compile(r"anterior|previous", re.IGNORECASE)
RECAP_BUTTON = re.compile(r"exibir recapitula|ver recapitula|view recap|open recap|recapitulação|recap", re.IGNORECASE)
TIME_RE = re.compile(r"\d{1,2}:\d{2}")
DATE_WORDS = re.compile(r"segunda|terça|terca|quarta|quinta|sexta|sábado|sabado|domingo|monday|tuesday|"
                        r"wednesday|thursday|friday|saturday|sunday|\d{1,2} de [a-zç]+|\d{1,2}/\d{1,2}",
                        re.IGNORECASE)


def _calendar_frame(page):
    for fr in page.frames:
        if "/calendar/" in (urlsplit(fr.url).path or ""):
            return fr
    return None


def _event_labels(frame) -> list[str]:
    try:
        return frame.evaluate("() => Array.from(document.querySelectorAll('[role=button][aria-label]'))"
                              ".map(e => e.getAttribute('aria-label') || '')")
    except Exception:
        return []


def run_calendar_probe(title: str, *, months_back: int = 3, output: Optional[str] = None,
                       wait: float = 20.0, headless: bool = False,
                       open_transcript: bool = True) -> dict[str, Any]:
    """Find a past meeting in the Teams calendar by title (in memory only) and
    follow the read-only path event -> "View recap" -> Transcript tab.

    The title is never written: the report only says whether and where it matched.
    Clicks: calendar app button, "previous" navigation, the matching event (opens
    its card), "View recap" and the Transcript tab, all through :func:`guarded_click`.
    """
    from cli_anything.teams.browser.auth import read_context, start_url
    from cli_anything.teams.core.textsearch import fold

    if not title or len(title.strip()) < 3:
        raise chrome.BrowserError("informe um título com pelo menos 3 caracteres")
    key = fold(title.strip())
    netlog = NetworkLog()
    started = time.monotonic()
    cal: dict[str, Any] = {"calendar_opened": False, "calendar_frame": None, "view": None,
                           "steps_back": 0, "events_per_step": [], "event_found": False,
                           "event_matches": 0, "event_label": None, "event_card_controls": [],
                           "recap_button": False, "recap_opened": False, "blocked": []}
    with chrome.open_context(headless=headless, extra_args=["--deny-permission-prompts"]) as ctx:
        # no init script: it stops the Outlook calendar frame from rendering events
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto(start_url(), wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(int(wait * 1000))
        reading = read_context(ctx)
        state = reading["state"]
        frames, tab, net = [], {"found": False, "clicked": False}, []
        if state == "signed_in":
            btn = page.locator(f'[data-tid="{CALENDAR_APP_TID}"]')
            if not btn.count():
                btn = page.get_by_role("button", name=CALENDAR_BUTTON)
            try:
                guarded_click(btn.first, "calendar_app")
                cal["calendar_opened"] = True
            except Exception as exc:
                cal["blocked"].append(f"calendar_app:{type(exc).__name__}")
            frame = None
            for _ in range(int(max(wait, 10) // 2) + 5):
                page.wait_for_timeout(2000)
                frame = _calendar_frame(page)
                if frame and _event_labels(frame):
                    break
            if frame:
                cal["calendar_frame"] = masking.mask_url(frame.url)
                cal["view"] = (urlsplit(frame.url).path.rstrip("/").split("/") or [""])[-1]
                hits: list[str] = []
                for step in range(months_back + 1):
                    labels = _event_labels(frame)
                    hits = [lab for lab in labels if key in fold(lab)]
                    cal["events_per_step"].append({"step_back": step,
                                                   "timed_events": sum(bool(TIME_RE.search(l)) for l in labels),
                                                   "title_matches": len(hits)})
                    if hits or step == months_back:
                        break
                    try:
                        guarded_click(frame.get_by_role("button", name=PREVIOUS_BUTTON).first, "previous")
                    except Exception as exc:
                        cal["blocked"].append(f"previous:{type(exc).__name__}")
                        break
                    cal["steps_back"] = step + 1
                    page.wait_for_timeout(6000)
                if hits:
                    lab = hits[0]
                    cal.update(event_found=True, event_matches=len(hits), event_label={
                        "words": len(lab.split()), "has_time": bool(TIME_RE.search(lab)),
                        "has_date_or_weekday": bool(DATE_WORDS.search(lab)),
                        "mentions_organizer": bool(re.search(r"organiz", lab, re.I))})
                    target = [e for e in frame.locator("[role=button][aria-label]").all()
                              if key in fold(e.get_attribute("aria-label") or "")][0]
                    before = set(frame.evaluate(_CONTROL_LABELS_JS))
                    try:
                        guarded_click(target, "calendar_event")
                        page.wait_for_timeout(6000)
                    except GuardError:
                        cal["blocked"].append("calendar_event:GuardError")
                    new = [l for l in frame.evaluate(_CONTROL_LABELS_JS) if l not in before]
                    cal["event_card_controls"] = [
                        {"label": masking.safe_label(l)["text"], "forbidden": bool(FORBIDDEN_CONTROL.search(l))}
                        for l in new][:20]
                    rec = frame.get_by_role("button", name=RECAP_BUTTON)
                    cal["recap_button"] = rec.count() > 0
                    if cal["recap_button"]:
                        ctx.on("response", netlog.on_response)
                        try:
                            guarded_click(rec.first, "recap_button")
                            cal["recap_opened"] = True
                            page.wait_for_timeout(int(wait * 1000))
                        except GuardError:
                            cal["blocked"].append("recap_button:GuardError")
            target_page = ctx.pages[-1]
            frames = _scan_frames(target_page)
            if cal["recap_opened"] and open_transcript:
                tab = _click_transcript_tab(target_page)
                if tab.get("clicked"):
                    target_page.wait_for_timeout(int(min(max(wait / 2, 5), 20) * 1000))
                    frames = _scan_frames(target_page)
            net = [NetworkLog.describe(r) for r in netlog.candidates]
    report = {
        "schema": REPORT_SCHEMA, "version": REPORT_VERSION, "mode": "calendar",
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "elapsed_seconds": round(time.monotonic() - started, 1),
        "input": {"title_length": len(title.strip()), "months_back": months_back},
        "session": state, "calendar": cal, "transcript_tab": tab,
        "summary": summarize(frames, net), "frames": frames,
        "network": {"responses": netlog.total, "by_domain": dict(netlog.by_domain.most_common(30)),
                    "transcript_candidates": net},
        "privacy": "estrutura apenas: o título buscado não é gravado; sem texto de falas, nomes, ids, cookies ou tokens",
    }
    leaks = masking.find_leaks(report, [title.strip()])
    if leaks:  # defensive: never write the searched title
        raise chrome.BrowserError("o relatório conteria o título buscado; nada foi gravado")
    path = output or default_report_path()
    write_report(report, path)
    report["report_path"] = os.path.abspath(path)
    return report


_CONTROL_LABELS_JS = (
    "() => Array.from(document.querySelectorAll('button,[role=button],a,[role=tab],[role=menuitem]'))"
    ".map(e => (e.getAttribute('aria-label') || e.innerText || '').trim().replace(/\\s+/g, ' '))"
    ".filter(Boolean)")
