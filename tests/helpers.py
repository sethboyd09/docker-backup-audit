from __future__ import annotations

from docker_backup_audit.model import Container, Mount, OffenSettings


def volume(name: str = "app_data", *, rw: bool = True) -> Mount:
    return Mount("volume", name, f"/var/lib/docker/volumes/{name}/_data", "/data", rw)


def bind(source: str, destination: str = "/data", *, rw: bool = True) -> Mount:
    return Mount("bind", None, source, destination, rw)


def container(
    *mounts: Mount,
    name: str = "app",
    image: str = "example/app:1",
    running: bool = True,
    project: str | None = "example",
    stop_label: str | None = None,
    archive_pre: bool = False,
) -> Container:
    return Container(name, image, project, running, list(mounts), stop_label, archive_pre)


def backup(*mounts: Mount, settings: OffenSettings | None = None) -> Container:
    return Container(
        "backup",
        "offen/docker-volume-backup:2",
        "example",
        True,
        list(mounts),
        offen=settings or OffenSettings(),
    )


def inspect_record(
    *,
    name: str = "/app",
    image: str = "example/app:1",
    source: str = "/srv/app",
    env: list[str] | None = None,
    labels: dict[str, str] | None = None,
) -> dict[str, object]:
    return {
        "Name": name,
        "Config": {"Image": image, "Labels": labels, "Env": env or []},
        "State": {"Running": True},
        "Mounts": [{"Type": "bind", "Source": source, "Destination": "/backup/app", "RW": True}],
    }
