"""Case- and accent-insensitive text matching that keeps original positions.

The transcripts are mostly Portuguese, so "homologação" must match
"HOMOLOGACAO". :func:`fold` removes diacritics (NFKD + drop combining marks)
and applies ``casefold``. :func:`fold_with_map` does the same character by
character and records, for every folded character, the index of the original
character it came from, so a match found in the folded text can be mapped back
to the original text (some characters expand: "ß" -> "ss", "ﬁ" -> "fi").
"""

from __future__ import annotations

import re
import unicodedata
from typing import Optional

from cli_anything.teams.core.model import TranscriptError

_KEY_SEPARATORS = re.compile(r"[\s_\-]+")


def nfc(text: Optional[str]) -> Optional[str]:
    """Compose accents (NFC). macOS hands file names in decomposed form (NFD)."""
    return unicodedata.normalize("NFC", text) if text else text


def display_width(text: str) -> int:
    """Terminal columns used by ``text``: combining marks take none, wide chars two."""
    width = 0
    for ch in text or "":
        if unicodedata.combining(ch) or unicodedata.category(ch) in ("Mn", "Me", "Cf"):
            continue
        width += 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
    return width


def loose_key(text: str) -> str:
    """Letters and digits only, without accents, case-folded.

    Lets an id written with accents find an entry whose id was generated from a
    decomposed (NFD) name before NFC normalization existed (``Previsa_o`` vs ``Previsão``).
    """
    return "".join(ch for ch in fold(text or "") if ch.isalnum())


def strip_accents(text: str) -> str:
    """Remove diacritics, keep case and every non-letter character."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def fold(text: str) -> str:
    """Accent-free, case-folded form used for comparisons."""
    return strip_accents(text).casefold()


def fold_key(text: Optional[str]) -> str:
    """Folded form that also treats ``_``, ``-`` and runs of spaces as one space.

    Used for client/project/speaker filters: ``"Acme_RJ"`` and ``"acme rj"`` match.
    """
    if not text:
        return ""
    return _KEY_SEPARATORS.sub(" ", fold(text)).strip()


def fold_with_map(text: str) -> tuple[str, list[int]]:
    """Fold ``text`` and return ``(folded, index_map)``.

    ``index_map[i]`` is the index in ``text`` of the character that produced
    ``folded[i]``.
    """
    out: list[str] = []
    index_map: list[int] = []
    for i, ch in enumerate(text):
        piece = fold(ch)
        out.append(piece)
        index_map.extend([i] * len(piece))
    return "".join(out), index_map


def compile_query(query: str, regex: bool = False) -> "re.Pattern[str]":
    """Build the pattern applied to folded text.

    Literal mode: the folded query with runs of whitespace matching any
    whitespace. Regex mode: accents are removed from the pattern (letters only,
    so ``\\s``/``\\w`` keep their meaning) and the match ignores case.
    """
    if query is None or not query.strip():
        raise TranscriptError("informe um texto para buscar")
    if regex:
        try:
            return re.compile(strip_accents(query), re.IGNORECASE)
        except re.error as exc:
            raise TranscriptError(f"expressão regular inválida: {exc}") from exc
    words = fold(query).split()
    return re.compile(r"\s+".join(re.escape(w) for w in words))


def find_spans(pattern: "re.Pattern[str]", text: str) -> list[tuple[int, int]]:
    """Return ``(start, end)`` spans in the *original* ``text`` for each match."""
    folded, index_map = fold_with_map(text)
    spans: list[tuple[int, int]] = []
    for m in pattern.finditer(folded):
        if m.end() == m.start():
            continue  # empty regex matches carry no information
        start = index_map[m.start()]
        end = index_map[m.end() - 1] + 1
        spans.append((start, end))
    return spans


def contains(needle: Optional[str], haystack: Optional[str]) -> bool:
    """Folded substring test (``_``/``-``/spaces equivalent)."""
    if not needle:
        return True
    return fold_key(needle) in fold_key(haystack or "")
