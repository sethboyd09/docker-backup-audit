from __future__ import annotations

from pathlib import Path

import pytest

from docker_backup_audit.errors import InputError
from docker_backup_audit.paths import exclusions_inside, matches, normalize, read_patterns, under


@pytest.mark.parametrize(
    ("path", "parent", "expected"),
    [
        ("/data", "/data", True),
        ("/data/app", "/data", True),
        ("/database", "/data", False),
        ("/data-archive/app", "/data", False),
        ("/data", "/data/app", False),
        ("/data/app/../db/", "/data/", True),
        ("/data/../database", "/data", False),
        ("/data", "/", True),
        ("/data/APP", "/data/app", False),
        ("//data//app", "/data", True),
    ],
)
def test_under_uses_posix_components(path: str, parent: str, expected: bool) -> None:
    assert under(path, parent) is expected


@pytest.mark.parametrize(
    ("path", "pattern", "expected"),
    [
        ("/srv/app/data", "/srv/*", True),
        ("/srv/app/data/db", "/srv/a??", True),
        ("/srv/app/data", "/srv/other*", False),
        ("/var/lib/docker/volumes/proj_data/_data", "/var/lib/docker/volumes/proj_*", True),
        ("/database", "/data", False),
        ("/srv/APP", "/srv/app", False),
        ("/srv/app", "/srv/app/", True),
        ("cache_data", "cache_*", True),
        ("/srv/app/data", "/srv/[ab]pp", True),
        ("/srv/app", "/srv/app/db", False),
    ],
)
def test_globs_match_whole_path_or_parent(path: str, pattern: str, expected: bool) -> None:
    assert matches(path, pattern) is expected


def test_partial_excludes_name_children_and_rooted_globs() -> None:
    patterns = ["/srv/app/cache", "/srv/app/logs/*", "/srv/app/*.tmp", "/srv/application/db"]
    assert exclusions_inside("/srv/app", patterns) == patterns[:3]


def test_read_patterns_supports_comments_bom_blanks_and_trailing_slashes(tmp_path: Path) -> None:
    path = tmp_path / "include.txt"
    path.write_text(
        "\ufeff# backup\n\n/srv/app/ # data\n/srv/app\n/var/lib/docker/volumes/*/\n",
        encoding="utf-8",
    )
    assert read_patterns(str(path)) == ["/srv/app", "/var/lib/docker/volumes/*"]
    assert read_patterns(None) == []
    assert normalize("/") == "/"


def test_unreadable_patterns_is_input_error(tmp_path: Path) -> None:
    with pytest.raises(InputError, match="Cannot read a path list"):
        read_patterns(str(tmp_path / "missing"))


def test_invalid_utf8_patterns_is_input_error(tmp_path: Path) -> None:
    path = tmp_path / "invalid"
    path.write_bytes(b"\xff")
    with pytest.raises(InputError):
        read_patterns(str(path))
