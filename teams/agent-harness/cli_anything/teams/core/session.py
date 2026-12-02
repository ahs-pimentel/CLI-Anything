"""Persistent CLI state: where imported transcripts live and which one is current.

State directory: ``$CLI_ANYTHING_TEAMS_HOME`` or ``~/.cli-anything-teams``.
``session.json`` holds ``{"current_transcript": "<abs path to normalized json>"}``.
There is no undo/redo: commands never modify a transcript in place; ``import``
always writes a new normalized file.
"""

from __future__ import annotations

import json
import os
import re
import unicodedata
from typing import Any, Optional

from cli_anything.teams.core import secure_fs


def state_dir() -> str:
    """Return the state directory (not created)."""
    env = os.environ.get("CLI_ANYTHING_TEAMS_HOME", "").strip()
    return os.path.abspath(env) if env else os.path.join(os.path.expanduser("~"), ".cli-anything-teams")


_secured: set[str] = set()


def secure_state_dir(create: bool = False) -> str:
    """Tighten permissions of the state folder (700/600), once per process.

    With ``create`` the folder is created (700) when missing.
    """
    root = state_dir()
    if create:
        secure_fs.ensure_private_dir(root)
    if os.path.isdir(root) and root not in _secured:
        secure_fs.tighten_tree(root)
        _secured.add(root)
    return root


def session_path() -> str:
    return os.path.join(state_dir(), "session.json")


def default_output_path(source_path: str) -> str:
    """Default location of the normalized JSON for a raw file."""
    # NFC first: macOS gives decomposed (NFD) names, whose combining accents are
    # not \w and would split words ("Previsa_o"). Ids keep composed accents.
    stem = unicodedata.normalize("NFC", os.path.splitext(os.path.basename(source_path))[0])
    safe = re.sub(r"[^\w.-]+", "_", stem, flags=re.UNICODE).strip("_") or "transcricao"
    return os.path.join(state_dir(), "transcripts", f"{safe}.json")


def _locked_save_json(path: str, data: Any, **dump_kwargs: Any) -> None:
    """Write JSON with an exclusive lock (pattern from cli-anything-plugin/guides/session-locking.md)."""
    secure_state_dir(create=True)
    secure_fs.private_parent(path, state_dir())
    try:
        f = open(path, "r+", encoding="utf-8")
    except FileNotFoundError:
        f = secure_fs.open_private(path, "w")
    with f:
        locked = False
        try:
            import fcntl
            fcntl.flock(f.fileno(), fcntl.LOCK_EX)
            locked = True
        except (ImportError, OSError):
            pass
        try:
            f.seek(0)
            f.truncate()
            json.dump(data, f, **dump_kwargs)
            f.flush()
        finally:
            if locked:
                fcntl.flock(f.fileno(), fcntl.LOCK_UN)


def load_session() -> dict[str, Any]:
    path = session_path()
    if not os.path.isfile(path):
        return {}
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (json.JSONDecodeError, OSError):
        return {}
    return data if isinstance(data, dict) else {}


def set_current(path: str) -> None:
    data = load_session()
    data["current_transcript"] = os.path.abspath(path)
    _locked_save_json(session_path(), data, ensure_ascii=False, indent=2)


def get_current() -> Optional[str]:
    return load_session().get("current_transcript")
