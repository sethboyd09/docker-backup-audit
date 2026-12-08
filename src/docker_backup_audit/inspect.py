from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path
from typing import cast

from .errors import InputError
from .model import Container, Mount, OffenSettings
from .offen import is_offen
from .paths import normalize

ALLOWED_ENV = frozenset(
    {"BACKUP_SOURCES", "BACKUP_STOP_DURING_BACKUP_LABEL", "BACKUP_EXCLUDE_REGEXP"}
)


def _mapping(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        raise InputError("Inspect containers, Config, State, Labels and mounts must be objects.")
    return cast(dict[str, object], value)


def _text(value: object) -> str:
    if not isinstance(value, str):
        raise InputError("Inspect names, images, labels and mount paths must be strings.")
    return value


def _boolean(value: object) -> bool:
    if not isinstance(value, bool):
        raise InputError("Inspect State.Running and mount RW must be true or false.")
    return value


def _settings(config: dict[str, object]) -> OffenSettings:
    env = config.get("Env") or []
    if not isinstance(env, list):
        raise InputError("An offen container's Env must be an array.")
    allowed: dict[str, str] = {}
    for entry in env:
        if not isinstance(entry, str):
            raise InputError("An offen container's Env entries must be strings.")
        key, separator, value = entry.partition("=")
        if separator and key in ALLOWED_ENV:
            allowed[key] = value
    sources = tuple(
        normalize(source.strip())
        for source in allowed.get("BACKUP_SOURCES", "/backup").split(",")
        if source.strip()
    )
    if any(not source.startswith("/") for source in sources):
        raise InputError("BACKUP_SOURCES must contain absolute paths inside the offen container.")
    try:
        exclude = (
            re.compile(allowed["BACKUP_EXCLUDE_REGEXP"])
            if allowed.get("BACKUP_EXCLUDE_REGEXP")
            else None
        )
    except (re.error, OverflowError) as exc:
        raise InputError("An offen BACKUP_EXCLUDE_REGEXP is invalid; check that setting.") from exc
    return OffenSettings(sources, allowed.get("BACKUP_STOP_DURING_BACKUP_LABEL", "true"), exclude)


def _mount(value: object) -> Mount:
    record = _mapping(value)
    kind = _text(record.get("Type", ""))
    source = _text(record.get("Source", ""))
    destination = _text(record.get("Destination", ""))
    name = record.get("Name")
    if kind in ("volume", "bind") and (
        not source.startswith("/") or not destination.startswith("/")
    ):
        raise InputError("Volume and bind mounts need absolute Source and Destination paths.")
    return Mount(
        kind,
        _text(name) if name is not None else None,
        normalize(source) if source else "",
        normalize(destination) if destination else "",
        _boolean(record.get("RW", True)),
    )


def parse_inspect(text: str, *, no_offen: bool = False) -> list[Container]:
    try:
        raw: object = json.loads(text)
    except (ValueError, RecursionError) as exc:
        raise InputError("Cannot parse inspect JSON; export a docker inspect JSON array.") from exc
    if not isinstance(raw, list):
        raise InputError("Inspect JSON must be an array of containers.")
    result: list[Container] = []
    for item in raw:
        record = _mapping(item)
        config = _mapping(record.get("Config", {}))
        state = _mapping(record.get("State", {}))
        labels = _mapping(config.get("Labels") or {})
        name = _text(record.get("Name", "")).lstrip("/")
        if not name:
            raise InputError("Each inspect container needs a nonempty Name.")
        image = _text(config.get("Image", ""))
        project = labels.get("com.docker.compose.project")
        stop_label = labels.get("docker-volume-backup.stop-during-backup")
        mounts = record.get("Mounts", [])
        if not isinstance(mounts, list):
            raise InputError("Each inspect Mounts field must be an array.")
        result.append(
            Container(
                name=name,
                image=image,
                project=_text(project) if project is not None else None,
                running=_boolean(state.get("Running", False)),
                mounts=[_mount(mount) for mount in mounts],
                stop_label=_text(stop_label) if stop_label is not None else None,
                archive_pre="docker-volume-backup.archive-pre" in labels,
                offen=_settings(config) if not no_offen and is_offen(image) else None,
            )
        )
    return result


def read_inspect(filename: str) -> str:
    try:
        return (
            sys.stdin.read() if filename == "-" else Path(filename).read_text(encoding="utf-8-sig")
        )
    except (OSError, ValueError, UnicodeError) as exc:
        raise InputError(
            "Cannot read inspect JSON as UTF-8; check the file and permissions."
        ) from exc


def _docker(argv: list[str]) -> str:
    try:
        completed = subprocess.run(argv, capture_output=True, text=True, check=True, timeout=60)
    except FileNotFoundError as exc:
        raise InputError(
            "Docker CLI not found; install it or use --inspect with an export."
        ) from exc
    except subprocess.TimeoutExpired as exc:
        raise InputError(
            "Docker did not respond within 60 seconds; check the Docker daemon."
        ) from exc
    except subprocess.CalledProcessError as exc:
        # Docker stderr can contain untrusted data. Never echo it or inspect output.
        raise InputError(
            f"Docker {argv[1]} failed (exit {exc.returncode}); "
            "check daemon access and Docker permissions."
        ) from exc
    except (OSError, ValueError, UnicodeError) as exc:
        raise InputError(
            "Cannot read Docker output; check Docker access or use --inspect."
        ) from exc
    return completed.stdout


def live_inspect() -> str:
    identifiers = _docker(["docker", "ps", "-aq"]).split()
    if not identifiers:
        return "[]"
    if any(re.fullmatch(r"[0-9a-fA-F]{1,64}", identifier) is None for identifier in identifiers):
        raise InputError("Docker ps returned invalid container IDs; use an inspect export.")
    return _docker(["docker", "inspect", *identifiers])
