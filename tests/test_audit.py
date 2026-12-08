from __future__ import annotations

import re

import pytest

from docker_backup_audit.audit import audit, is_data_mount
from docker_backup_audit.errors import InputError
from docker_backup_audit.model import Mount, OffenSettings

from .helpers import backup, bind, container, volume


def test_includes_cover_binds_and_volume_host_paths() -> None:
    report = audit(
        [container(bind("/srv/app"), volume())], include=["/srv", "/var/lib/docker/volumes"]
    )
    assert [f.code for f in report.findings] == ["COVERED", "COVERED"]
    assert report.summary == {
        "data_mounts": 2,
        "covered": 2,
        "not_covered": 0,
        "partly": 0,
        "skipped": 0,
    }
    assert report.verdict == "covered"
    assert report.exit_code == 0
    assert report.containers[0].mounts[0].covered_by == ["include:/srv"]


@pytest.mark.parametrize("rw", [True, False])
def test_missing_coverage_and_prefix_trap(rw: bool) -> None:
    report = audit([container(bind("/database", rw=rw))], include=["/data"])
    code = "NOT_COVERED" if rw else "NOT_COVERED_READONLY"
    assert any(f.code == code and f.mount == "/database" for f in report.findings)
    assert report.summary["not_covered"] == 1
    assert report.exit_code == (2 if rw else 1)
    assert report.verdict == ("gaps" if rw else "check")


@pytest.mark.parametrize("pattern", ["/srv/app", "/srv/a*", "/srv"])
def test_exclude_beats_include(pattern: str) -> None:
    report = audit([container(bind("/srv/app/data"))], include=["/srv"], exclude=[pattern])
    assert report.summary["not_covered"] == 1
    assert any(f.code == "NOT_COVERED" for f in report.findings)


@pytest.mark.parametrize("excluded", ["/srv/app/db", "/srv/app/cache/*", "/srv/app/*.tmp"])
def test_child_exclude_makes_mount_partial(excluded: str) -> None:
    report = audit([container(bind("/srv/app"))], include=["/srv"], exclude=[excluded])
    assert report.summary["partly"] == 1
    assert report.exit_code == 1
    assert any(f.code == "PARTLY_COVERED" and excluded in f.message for f in report.findings)
    assert not any(f.code == "COVERED" for f in report.findings)


def test_sibling_exclude_does_not_make_mount_partial() -> None:
    report = audit([container(bind("/srv/app"))], include=["/srv"], exclude=["/srv/application/db"])
    assert report.exit_code == 0


def test_glob_volume_include() -> None:
    report = audit(
        [container(volume("proj_data"), volume("other_data"))],
        include=["/var/lib/docker/volumes/proj_*"],
    )
    assert report.summary["covered"] == 1
    assert report.summary["not_covered"] == 1


@pytest.mark.parametrize("pattern", ["/srv", "/srv/a*", "/srv/app"])
def test_skip_takes_priority_over_excludes_and_coverage(pattern: str) -> None:
    report = audit(
        [container(bind("/srv/app"))], include=["/srv"], exclude=["/srv"], skip=[pattern]
    )
    assert [f.code for f in report.findings] == ["SKIPPED"]
    assert report.summary["skipped"] == 1
    assert report.exit_code == 0


@pytest.mark.parametrize("pattern", ["big_cache", "big_*", "/var/lib/docker/volumes/big_cache"])
def test_skip_volume_by_name_or_host_path(pattern: str) -> None:
    report = audit([container(volume("big_cache"))], include=["/srv"], skip=[pattern])
    assert report.exit_code == 0
    assert report.summary["skipped"] == 1


@pytest.mark.parametrize(
    "path",
    [
        "/proc",
        "/proc/sys",
        "/sys/devices",
        "/dev/net/tun",
        "/run/daemon",
        "/var/run",
        "/etc/localtime",
        "/etc/timezone",
        "/etc/hostname",
        "/etc/hosts",
        "/etc/resolv.conf",
        "/custom/docker.sock",
    ],
)
def test_system_mounts_are_ignored(path: str) -> None:
    report = audit([container(bind(path))], include=[])
    assert report.summary["data_mounts"] == 0
    assert [f.code for f in report.findings] == ["NO_DATA_MOUNTS"]


@pytest.mark.parametrize("kind", ["tmpfs", "npipe", "image", "cluster"])
def test_non_data_mount_types_are_ignored(kind: str) -> None:
    assert not is_data_mount(Mount(kind, None, "/srv/app", "/data", True))


@pytest.mark.parametrize("path", ["/process", "/system", "/device", "/runner", "/var/runtime"])
def test_system_filter_uses_path_boundaries(path: str) -> None:
    assert is_data_mount(bind(path))


@pytest.mark.parametrize("skipped", [False, True])
def test_anonymous_volume_warning_alongside_coverage_or_skip(skipped: bool) -> None:
    name = "aB12" * 16
    report = audit(
        [container(volume(name))],
        include=["/var/lib/docker/volumes"],
        skip=[name] if skipped else [],
    )
    assert {f.code for f in report.findings} == {
        "ANONYMOUS_VOLUME",
        "SKIPPED" if skipped else "COVERED",
    }
    assert report.exit_code == 1


@pytest.mark.parametrize("name", ["a" * 63, "a" * 65, "z" * 64, "named_data"])
def test_explicit_names_are_not_anonymous(name: str) -> None:
    report = audit([container(volume(name))], include=["/var/lib/docker/volumes"])
    assert report.exit_code == 0


def test_stopped_container_mounts_checked_once() -> None:
    report = audit([container(volume(), bind("/srv/app"), running=False)], include=[])
    codes = [f.code for f in report.findings]
    assert codes.count("STOPPED_CONTAINER") == 1
    assert codes.count("NOT_COVERED") == 2
    assert "NO_DATA_MOUNTS" not in codes


def test_stateless_container_and_empty_inventory_do_not_warn_stale_include() -> None:
    report = audit([container()], include=["/srv"])
    assert [f.code for f in report.findings] == ["NO_DATA_MOUNTS"]
    assert report.exit_code == 0
    assert audit([], include=["/srv"]).exit_code == 0


def test_stale_include_compares_both_parent_directions_and_ignores_globs() -> None:
    report = audit(
        [container(bind("/srv/app"))],
        include=["/srv", "/srv/app", "/srv/app/db", "/srv/old", "/unmatched/*"],
    )
    assert [f.mount for f in report.findings if f.code == "STALE_INCLUDE"] == ["/srv/old"]
    assert "non-Docker" in next(f.message for f in report.findings if f.code == "STALE_INCLUDE")


def test_no_coverage_source_is_input_error_but_empty_include_is_explicit() -> None:
    with pytest.raises(InputError, match="Nothing describes your backup"):
        audit([container(volume())])
    assert audit([container(volume())], include=[]).exit_code == 2


def test_offen_volume_coverage_reports_container_and_omits_own_mounts() -> None:
    report = audit([container(volume()), backup(volume_at_backup("app_data"))])
    assert report.summary["data_mounts"] == 1
    assert report.summary["covered"] == 1
    assert report.exit_code == 0
    assert "backup" in next(f.message for f in report.findings if f.code == "COVERED")


def volume_at_backup(name: str, destination: str = "/backup/data") -> Mount:
    mount = volume(name)
    return Mount(mount.type, mount.name, mount.source, destination, False)


def test_offen_bind_parent_and_prefix_trap() -> None:
    report = audit(
        [
            container(bind("/srv/app/data"), bind("/srv/application/data")),
            backup(bind("/srv/app", "/backup/app", rw=False)),
        ]
    )
    assert report.summary["covered"] == 1
    assert report.summary["not_covered"] == 1


def test_offen_child_bind_does_not_cover_parent() -> None:
    report = audit(
        [container(bind("/srv/app")), backup(bind("/srv/app/data", "/backup/app", rw=False))]
    )
    assert report.summary["not_covered"] == 1


def test_offen_coverage_is_independent_of_host_excludes() -> None:
    report = audit(
        [container(bind("/srv/app")), backup(bind("/srv/app", "/backup/app"))],
        include=["/srv"],
        exclude=["/srv"],
    )
    assert report.exit_code == 0
    assert report.containers[0].mounts[0].covered_by == ["offen:backup"]


def test_offen_custom_sources_and_source_boundary() -> None:
    report = audit(
        [
            container(volume("yes"), volume("no")),
            backup(
                volume_at_backup("yes", "/archive/data"),
                volume_at_backup("no", "/archives/data"),
                settings=OffenSettings(("/archive", "/extra")),
            ),
        ]
    )
    assert report.summary["covered"] == 1
    assert report.summary["not_covered"] == 1


def test_offen_regexp_excludes_volume_and_mapped_bind_child() -> None:
    report = audit(
        [
            container(volume(), bind("/srv/app/cache")),
            backup(
                volume_at_backup("app_data"),
                bind("/srv/app", "/backup/app"),
                settings=OffenSettings(exclude=re.compile(r"^/backup/(data|app/cache)$")),
            ),
        ]
    )
    assert report.summary["not_covered"] == 2


def test_offen_unused_source_is_warning() -> None:
    report = audit(
        [
            container(volume()),
            backup(volume_at_backup("app_data"), volume_at_backup("old", "/backup/old")),
        ]
    )
    unused = [f for f in report.findings if f.code == "OFFEN_SOURCE_UNUSED"]
    assert [(f.container, f.mount) for f in unused] == [("backup", "old")]
    assert report.exit_code == 1


def test_offen_excluded_child_is_still_a_used_source() -> None:
    report = audit(
        [
            container(bind("/srv/app/cache")),
            backup(
                bind("/srv/app", "/backup/app"),
                settings=OffenSettings(exclude=re.compile(r"^/backup/app/cache$")),
            ),
        ]
    )
    assert report.summary["not_covered"] == 1
    assert not any(f.code == "OFFEN_SOURCE_UNUSED" for f in report.findings)


def test_offen_system_source_used_by_another_container_is_not_unused() -> None:
    report = audit(
        [
            container(bind("/etc/localtime")),
            backup(bind("/etc/localtime", "/backup/time")),
        ]
    )
    assert report.summary["data_mounts"] == 0
    assert not any(f.code == "OFFEN_SOURCE_UNUSED" for f in report.findings)


@pytest.mark.parametrize(
    "image",
    [
        "postgres:17",
        "docker.io/library/postgres:16-alpine",
        "ghcr.io/immich-app/postgres:14-vectorchord0.4.3",
        "mysql:8",
        "mariadb:11",
        "mongo:7",
        "redis:7",
        "valkey:8",
        "influxdb:2",
        "couchdb:3",
        "clickhouse/clickhouse:1",
        "timescale/timescaledb:latest",
        "postgis/postgis:17",
    ],
)
def test_covered_database_live_copy_is_warning(image: str) -> None:
    report = audit([container(volume(), image=image)], include=["/var/lib/docker/volumes"])
    assert {f.code for f in report.findings} == {"COVERED", "DATABASE_LIVE_COPY"}
    assert report.exit_code == 1


@pytest.mark.parametrize(("running", "archive_pre"), [(False, False), (True, True)])
def test_stopped_database_or_archive_hook_suppresses_live_copy(
    running: bool, archive_pre: bool
) -> None:
    report = audit(
        [container(volume(), image="postgres", running=running, archive_pre=archive_pre)],
        include=["/var/lib/docker/volumes"],
    )
    assert not any(f.code == "DATABASE_LIVE_COPY" for f in report.findings)


def test_uncovered_or_skipped_database_has_no_live_copy_warning() -> None:
    choices: list[list[str]] = [[], ["app_data"]]
    for skip in choices:
        report = audit([container(volume(), image="postgres")], include=[], skip=skip)
        assert not any(f.code == "DATABASE_LIVE_COPY" for f in report.findings)


@pytest.mark.parametrize(
    ("label", "setting", "safe"),
    [("true", "true", True), ("service1", "service1", True), ("true", "service1", False)],
)
def test_offen_stop_label_must_match_covering_backup(label: str, setting: str, safe: bool) -> None:
    report = audit(
        [
            container(volume(), image="postgres", stop_label=label),
            backup(volume_at_backup("app_data"), settings=OffenSettings(stop_label=setting)),
        ]
    )
    assert any(f.code == "DATABASE_LIVE_COPY" for f in report.findings) is not safe


def test_stop_label_without_covering_offen_does_not_suppress_database_warning() -> None:
    report = audit(
        [container(volume(), image="postgres", stop_label="true")],
        include=["/var/lib/docker/volumes"],
    )
    assert any(f.code == "DATABASE_LIVE_COPY" for f in report.findings)


def test_findings_are_sorted_by_severity_and_counts_count_mounts() -> None:
    report = audit(
        [container(bind("/srv/covered"), bind("/missing", rw=False), volume("a" * 64))],
        include=["/srv"],
    )
    assert report.summary["data_mounts"] == 3
    assert report.summary["not_covered"] == 2
    severities = [f.severity for f in report.findings]
    assert severities == sorted(severities, key={"error": 0, "warning": 1, "info": 2}.__getitem__)
