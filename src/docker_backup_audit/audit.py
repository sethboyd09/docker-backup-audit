from __future__ import annotations

import posixpath
import re

from .errors import InputError
from .model import Container, ContainerResult, Finding, Mount, MountResult, Report, Status
from .offen import BackupMount, backup_mounts, is_database
from .paths import exclusions_inside, is_glob, matches, normalize, under

SYSTEM_TREES = ("/proc", "/sys", "/dev", "/run", "/var/run")
SYSTEM_FILES = frozenset(
    {"/etc/localtime", "/etc/timezone", "/etc/hostname", "/etc/hosts", "/etc/resolv.conf"}
)


def is_data_mount(mount: Mount) -> bool:
    source = normalize(mount.source)
    return (
        mount.type in ("volume", "bind")
        and source not in SYSTEM_FILES
        and posixpath.basename(source) != "docker.sock"
        and not any(under(source, path) for path in SYSTEM_TREES)
    )


def _skipped(mount: Mount, skip: list[str]) -> bool:
    return any(
        matches(mount.source, pattern)
        or (mount.type == "volume" and mount.name is not None and matches(mount.name, pattern))
        for pattern in skip
    )


def _database_safe(container: Container, backups: list[BackupMount]) -> bool:
    if not container.running or container.archive_pre:
        return True
    return any(
        backup.container.offen is not None
        and container.stop_label == backup.container.offen.stop_label
        for backup in backups
    )


def _check_mount(
    container: Container,
    mount: Mount,
    report: Report,
    include: list[str],
    exclude: list[str],
    skip: list[str],
    backups: list[BackupMount],
) -> MountResult:
    identifier = mount.identifier
    findings = report.findings
    if mount.type == "volume" and mount.name and re.fullmatch(r"[0-9a-fA-F]{64}", mount.name):
        findings.append(
            Finding(
                "ANONYMOUS_VOLUME",
                "warning",
                container.name,
                identifier,
                "This anonymous volume is easy to lose or miss in backups. Give it an explicit "
                "name; compose down -v or --renew-anon-volumes can remove it.",
            )
        )
    status: Status
    covered_by: list[str] = []
    covering_backups = [backup for backup in backups if backup.covers(mount)]
    includes = [path for path in include if matches(mount.source, path)]
    excluded = any(matches(mount.source, path) for path in exclude)
    partial = exclusions_inside(mount.source, exclude) if includes and not excluded else []
    if _skipped(mount, skip):
        status = "skipped"
        findings.append(
            Finding("SKIPPED", "info", container.name, identifier, "You chose to skip this mount.")
        )
    elif covering_backups or (includes and not excluded and not partial):
        status = "covered"
        covered_by = list(dict.fromkeys(f"offen:{b.container.name}" for b in covering_backups))
        if includes and not excluded and not partial:
            covered_by.extend(f"include:{path}" for path in includes)
        findings.append(
            Finding(
                "COVERED",
                "info",
                container.name,
                identifier,
                "Covered by "
                + ", ".join(covered_by)
                + ". Keep checking new mounts as you add apps.",
            )
        )
    elif partial:
        status = "partly"
        covered_by = [f"include:{path}" for path in includes]
        findings.append(
            Finding(
                "PARTLY_COVERED",
                "warning",
                container.name,
                identifier,
                "Only part of this mount is covered; excluded paths: "
                + ", ".join(partial)
                + ". Check whether those files need a backup too.",
            )
        )
    else:
        status = "not_covered"
        findings.append(
            Finding(
                "NOT_COVERED" if mount.rw else "NOT_COVERED_READONLY",
                "error" if mount.rw else "warning",
                container.name,
                identifier,
                "No backup source covers this "
                + ("writable" if mount.rw else "read-only")
                + " mount. Add its host path to your backup or mount it into offen's sources."
                + (
                    " If you keep this input elsewhere, confirm that copy is backed up."
                    if not mount.rw
                    else ""
                ),
            )
        )
    if (
        status in ("covered", "partly")
        and is_database(container.image)
        and not _database_safe(container, covering_backups)
    ):
        findings.append(
            Finding(
                "DATABASE_LIVE_COPY",
                "warning",
                container.name,
                identifier,
                "Copying files while the database runs may produce an unusable backup. "
                "Make a database dump first or configure offen to stop this container during backup.",
            )
        )
    return MountResult(
        mount.type, mount.name, mount.source, mount.destination, mount.rw, status, covered_by
    )


def audit(
    containers: list[Container],
    *,
    include: list[str] | None = None,
    exclude: list[str] | None = None,
    skip: list[str] | None = None,
) -> Report:
    if include is None and not any(container.offen is not None for container in containers):
        raise InputError(
            "Nothing describes your backup; supply --include or an offen backup container."
        )
    include_paths, exclude_paths, skip_paths = include or [], exclude or [], skip or []
    report = Report()
    backups = backup_mounts(containers)
    data: list[tuple[Container, Mount]] = []
    for container in sorted(containers, key=lambda item: (item.project or "", item.name)):
        mounts = (
            [] if container.offen is not None else [m for m in container.mounts if is_data_mount(m)]
        )
        data.extend((container, mount) for mount in mounts)
        if not container.running:
            report.findings.append(
                Finding(
                    "STOPPED_CONTAINER",
                    "info",
                    container.name,
                    None,
                    "This container is stopped; its data mounts are still checked for backup coverage.",
                )
            )
        elif not mounts and container.offen is None:
            report.findings.append(
                Finding(
                    "NO_DATA_MOUNTS",
                    "info",
                    container.name,
                    None,
                    "No data mounts: anything written inside this container is lost when it is "
                    "recreated. This is fine for a stateless app.",
                )
            )
        results = [
            _check_mount(
                container, mount, report, include_paths, exclude_paths, skip_paths, backups
            )
            for mount in mounts
        ]
        report.containers.append(
            ContainerResult(
                container.name, container.image, container.project, container.running, results
            )
        )
    # There is no useful stale-include comparison when Docker has no data to
    # protect, or the user intentionally skips all of it (see SPEC_NOTES.md).
    if any(not _skipped(mount, skip_paths) for _, mount in data):
        for path in include_paths:
            if not is_glob(path) and not any(
                under(mount.source, path) or under(path, mount.source) for _, mount in data
            ):
                report.findings.append(
                    Finding(
                        "STALE_INCLUDE",
                        "warning",
                        None,
                        path,
                        "This include backs up nothing Docker uses; was a mount renamed or removed? "
                        "It may still back up useful non-Docker files.",
                    )
                )
    for backup in backups:
        if not any(
            backup.destination_for(mount) is not None
            for container in containers
            if container is not backup.container
            for mount in container.mounts
        ):
            report.findings.append(
                Finding(
                    "OFFEN_SOURCE_UNUSED",
                    "warning",
                    backup.container.name,
                    backup.mount.identifier,
                    "No other container uses this offen backup source. Check for an old volume "
                    "or a renamed mount before removing it from your backup settings.",
                )
            )
    severity_order = {"error": 0, "warning": 1, "info": 2}
    report.findings.sort(key=lambda finding: severity_order[finding.severity])
    return report
