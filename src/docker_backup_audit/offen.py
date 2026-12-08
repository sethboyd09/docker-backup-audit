from __future__ import annotations

import posixpath
from dataclasses import dataclass

from .model import Container, Mount
from .paths import normalize, under

DATABASES = frozenset(
    {
        "postgres",
        "mysql",
        "mariadb",
        "mongo",
        "redis",
        "valkey",
        "influxdb",
        "couchdb",
        "clickhouse",
        "timescaledb",
        "postgis",
    }
)


def repository(image: str) -> str:
    """Remove a digest and a tag without confusing a registry's port for a tag."""
    image = image.split("@", 1)[0]
    prefix, separator, basename = image.rpartition("/")
    return prefix + separator + basename.split(":", 1)[0]


def is_offen(image: str) -> bool:
    repo = repository(image)
    return repo == "offen/docker-volume-backup" or repo.endswith("/offen/docker-volume-backup")


def is_database(image: str) -> bool:
    return repository(image).rsplit("/", 1)[-1] in DATABASES


@dataclass(frozen=True)
class BackupMount:
    container: Container
    mount: Mount

    def destination_for(self, mount: Mount) -> str | None:
        if self.mount.type == "volume" and mount.type == "volume":
            if self.mount.name and self.mount.name == mount.name:
                return normalize(self.mount.destination)
        elif self.mount.type == "bind" and mount.type == "bind":
            if under(mount.source, self.mount.source):
                relative = posixpath.relpath(normalize(mount.source), normalize(self.mount.source))
                return normalize(posixpath.join(self.mount.destination, relative))
        return None

    def covers(self, mount: Mount) -> bool:
        destination = self.destination_for(mount)
        settings = self.container.offen
        return (
            destination is not None
            and settings is not None
            and not (settings.exclude and settings.exclude.search(destination))
        )


def backup_mounts(containers: list[Container]) -> list[BackupMount]:
    result: list[BackupMount] = []
    for container in containers:
        settings = container.offen
        if settings is None:
            continue
        for mount in container.mounts:
            if (
                mount.type in ("volume", "bind")
                and any(under(mount.destination, source) for source in settings.sources)
                and not (settings.exclude and settings.exclude.search(mount.destination))
            ):
                result.append(BackupMount(container, mount))
    return result
