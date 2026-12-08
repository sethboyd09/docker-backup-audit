from __future__ import annotations

import json

import pytest

from docker_backup_audit.errors import InputError
from docker_backup_audit.inspect import parse_inspect
from docker_backup_audit.offen import is_database, is_offen, repository

from .helpers import inspect_record


@pytest.mark.parametrize(
    "image",
    [
        "offen/docker-volume-backup",
        "offen/docker-volume-backup:v2.43.0",
        "docker.io/offen/docker-volume-backup:latest",
        "registry.example:5000/mirror/offen/docker-volume-backup:v2",
        "ghcr.io/offen/docker-volume-backup@sha256:123abc",
    ],
)
def test_offen_repository_detection_with_registry_tag_and_digest(image: str) -> None:
    assert is_offen(image)
    parsed = parse_inspect(json.dumps([inspect_record(image=image)]))
    assert parsed[0].offen is not None


@pytest.mark.parametrize(
    "image",
    [
        "someone/docker-volume-backup:2",
        "offen/docker-volume-backup-extra:2",
        "fakeoffen/docker-volume-backup",
        "offen/docker-volume-backup/other",
        "offen/docker-volume-backup.example",
    ],
)
def test_similar_images_are_not_offen(image: str) -> None:
    assert not is_offen(image)


def test_repository_does_not_strip_registry_port() -> None:
    assert repository("registry.example:5000/team/postgres:17@sha256:abc") == (
        "registry.example:5000/team/postgres"
    )
    assert not is_database("postgres-exporter:1")
    assert not is_database("my-postgres:1")


def test_only_allowed_offen_settings_are_retained() -> None:
    secret = "synthetic-password-never-print"
    raw = inspect_record(
        name="/backup",
        image="offen/docker-volume-backup:2",
        env=[
            f"POSTGRES_PASSWORD={secret}",
            f"AWS_SECRET_ACCESS_KEY={secret}",
            "BACKUP_SOURCES=/archive/, /extra",
            "BACKUP_STOP_DURING_BACKUP_LABEL=database",
            "BACKUP_EXCLUDE_REGEXP=^/archive/cache",
        ],
        labels={"com.docker.compose.project": "home"},
    )
    parsed = parse_inspect(json.dumps([raw]))[0]
    assert parsed.name == "backup"
    assert parsed.project == "home"
    settings = parsed.offen
    assert settings is not None
    assert settings.sources == ("/archive", "/extra")
    assert settings.stop_label == "database"
    assert settings.exclude is not None
    assert settings.exclude.search("/archive/cache")
    assert secret not in repr(parsed)
    assert not hasattr(parsed, "env")


def test_offen_defaults_and_no_offen_flag() -> None:
    text = json.dumps([inspect_record(image="offen/docker-volume-backup:2")])
    settings = parse_inspect(text)[0].offen
    assert settings is not None
    assert settings.sources == ("/backup",)
    assert settings.stop_label == "true"
    assert settings.exclude is None
    assert parse_inspect(text, no_offen=True)[0].offen is None


def test_non_offen_env_is_not_interpreted() -> None:
    # An invalid regex in an ordinary application's environment is irrelevant.
    text = json.dumps([inspect_record(env=["BACKUP_EXCLUDE_REGEXP=["])])
    assert parse_inspect(text)[0].offen is None


def test_archive_pre_is_presence_only_and_command_is_not_retained() -> None:
    secret = "synthetic-hook-password"
    text = json.dumps(
        [inspect_record(labels={"docker-volume-backup.archive-pre": f"dump --password={secret}"})]
    )
    parsed = parse_inspect(text)[0]
    assert parsed.archive_pre
    assert secret not in repr(parsed)


@pytest.mark.parametrize(
    "text",
    ["not JSON", "{}", "null", "[null]", "[{}]", '[{"Name":"/x","Mounts":{}}]'],
)
def test_bad_inspect_has_safe_input_error(text: str) -> None:
    with pytest.raises(InputError):
        parse_inspect(text)


@pytest.mark.parametrize(
    ("key", "value"),
    [("Config", []), ("State", []), ("Mounts", "secret"), ("Name", 42)],
)
def test_wrong_container_field_types_are_input_errors(key: str, value: object) -> None:
    record = inspect_record()
    record[key] = value
    with pytest.raises(InputError):
        parse_inspect(json.dumps([record]))


@pytest.mark.parametrize("field", ["Source", "Destination", "RW"])
def test_wrong_mount_field_types_are_input_errors(field: str) -> None:
    record = inspect_record()
    mount: dict[str, object] = {
        "Type": "bind",
        "Source": "/srv/app",
        "Destination": "/data",
        "RW": True,
    }
    mount[field] = "yes" if field == "RW" else 42
    record["Mounts"] = [mount]
    with pytest.raises(InputError):
        parse_inspect(json.dumps([record]))


def test_invalid_offen_regex_is_rejected_without_echoing_value() -> None:
    text = json.dumps(
        [inspect_record(image="offen/docker-volume-backup", env=["BACKUP_EXCLUDE_REGEXP=[secret"])]
    )
    with pytest.raises(InputError) as caught:
        parse_inspect(text)
    assert "[secret" not in str(caught.value)
    assert "BACKUP_EXCLUDE_REGEXP" in str(caught.value)
