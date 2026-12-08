from __future__ import annotations

import posixpath
from fnmatch import fnmatchcase
from pathlib import Path

from .errors import InputError


def normalize(path: str) -> str:
    """Normalize lexically, without consulting the host filesystem or symlinks."""
    result = posixpath.normpath(path)
    # POSIX permits special treatment of exactly two leading slashes; Docker
    # host paths here use a single root regardless of the audit machine's OS.
    return "/" + result.lstrip("/") if result.startswith("/") else result


def under(path: str, parent: str) -> bool:
    path, parent = normalize(path), normalize(parent)
    return path == parent or path.startswith(parent.rstrip("/") + "/")


def parents(path: str) -> list[str]:
    path = normalize(path)
    result = [path]
    while (parent := posixpath.dirname(path)) and parent != path:
        result.append(parent)
        path = parent
    return result


def is_glob(pattern: str) -> bool:
    return any(char in pattern for char in "*?[")


def matches(path: str, pattern: str) -> bool:
    """Match a whole path or any parent; fnmatch stays case-sensitive on Windows."""
    return any(fnmatchcase(parent, normalize(pattern)) for parent in parents(path))


def exclusions_inside(path: str, patterns: list[str]) -> list[str]:
    """Find concrete child exclusions and globs rooted inside a mount."""
    result: list[str] = []
    for pattern in patterns:
        if not is_glob(pattern):
            if under(pattern, path) and normalize(pattern) != normalize(path):
                result.append(pattern)
            continue
        # A wildcard may name files that inspect cannot enumerate. A literal
        # directory prefix inside the mount is enough to flag possible gaps.
        first_glob = min(i for i, char in enumerate(pattern) if char in "*?[")
        prefix = posixpath.dirname(pattern[:first_glob]) or "."
        if under(prefix, path):
            result.append(pattern)
    return result


def read_patterns(filename: str | None) -> list[str]:
    if filename is None:
        return []
    try:
        text = Path(filename).read_text(encoding="utf-8-sig")
    except (OSError, ValueError, UnicodeError) as exc:
        raise InputError(
            "Cannot read a path list as UTF-8; check the file and permissions."
        ) from exc
    return list(
        dict.fromkeys(
            normalize(path)
            for line in text.splitlines()
            if (path := line.partition("#")[0].strip())
        )
    )
