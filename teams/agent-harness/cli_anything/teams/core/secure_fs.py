"""Owner-only permissions for everything under ``$CLI_ANYTHING_TEAMS_HOME``.

Transcripts, the Chrome profile and probe reports are private: folders are
created with mode 700 and files with 600. A state folder created by an older
version (755/644) is tightened the next time the CLI uses it.
"""

from __future__ import annotations

import os
import stat
from typing import Optional

DIR_MODE = 0o700
FILE_MODE = 0o600


def ensure_private_dir(path: str) -> str:
    """Create ``path`` (and missing parents inside it) with 700; tighten if it exists."""
    path = os.path.abspath(path)
    os.makedirs(path, mode=DIR_MODE, exist_ok=True)
    _chmod(path, DIR_MODE)
    return path


def _chmod(path: str, mode: int) -> None:
    try:
        if stat.S_IMODE(os.lstat(path).st_mode) != mode and not os.path.islink(path):
            os.chmod(path, mode)
    except OSError:
        pass


def is_inside(path: str, root: str) -> bool:
    path, root = os.path.abspath(path), os.path.abspath(root)
    return path == root or path.startswith(root.rstrip(os.sep) + os.sep)


def private_parent(path: str, root: str) -> None:
    """Make every folder from ``root`` down to ``path``'s parent private."""
    parent = os.path.dirname(os.path.abspath(path))
    if not is_inside(parent, root):
        os.makedirs(parent, exist_ok=True)
        return
    ensure_private_dir(root)
    rel = os.path.relpath(parent, os.path.abspath(root))
    cur = os.path.abspath(root)
    if rel != ".":
        for part in rel.split(os.sep):
            cur = os.path.join(cur, part)
            ensure_private_dir(cur)


def open_private(path: str, mode: str = "w", encoding: Optional[str] = "utf-8"):
    """Open a file for writing so that a new file is created with 600."""
    flags = os.O_WRONLY | os.O_CREAT | (os.O_APPEND if "a" in mode else os.O_TRUNC)
    fd = os.open(path, flags, FILE_MODE)
    _chmod(path, FILE_MODE)
    if "b" in mode:
        return os.fdopen(fd, mode)
    return os.fdopen(fd, mode, encoding=encoding)


def tighten_tree(root: str, skip: tuple[str, ...] = ("chrome-profile",)) -> None:
    """Set 700 on folders and 600 on files under ``root`` (not following links).

    ``skip`` lists top-level entries left alone (Chrome manages its own profile
    files; the profile folder itself is still made 700).
    """
    if not os.path.isdir(root):
        return
    _chmod(root, DIR_MODE)
    for name in os.listdir(root):
        path = os.path.join(root, name)
        if os.path.islink(path):
            continue
        if name in skip:
            if os.path.isdir(path):
                _chmod(path, DIR_MODE)
            continue
        if os.path.isdir(path):
            for dirpath, dirnames, filenames in os.walk(path):
                _chmod(dirpath, DIR_MODE)
                for f in filenames:
                    fp = os.path.join(dirpath, f)
                    if not os.path.islink(fp):
                        _chmod(fp, FILE_MODE)
        else:
            _chmod(path, FILE_MODE)
