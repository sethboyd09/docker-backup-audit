from __future__ import annotations

import io
import json
import subprocess
from pathlib import Path
from typing import cast

import pytest

from docker_backup_audit import __version__
from docker_backup_audit.audit import audit
from docker_backup_audit.cli import main
from docker_backup_audit.errors import InputError
from docker_backup_audit.inspect import live_inspect
from docker_backup_audit.model import Finding, Report
from docker_backup_audit.report import text_report

from .helpers import bind, container, inspect_record


def write_inputs(tmp_path: Path) -> tuple[str, str]:
    inspect = tmp_path / "inspect.json"
    include = tmp_path / "include.txt"
    inspect.write_text(json.dumps([inspect_record()]), encoding="utf-8")
    include.write_text("/srv\n", encoding="utf-8")
    return str(inspect), str(include)


def test_cli_json_schema_and_no_env_leak(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    inspect, include = write_inputs(tmp_path)
    secret = "synthetic-secret-only-in-env"
    Path(inspect).write_text(
        json.dumps([inspect_record(env=[f"PASSWORD={secret}"])]), encoding="utf-8"
    )
    assert main(["--inspect", inspect, "--include", include, "--json"]) == 0
    captured = capsys.readouterr()
    assert not captured.err
    assert secret not in captured.out
    report = cast(dict[str, object], json.loads(captured.out))
    assert set(report) == {"tool", "version", "containers", "findings", "summary", "verdict"}
    assert report["tool"] == "docker-backup-audit"
    assert report["version"] == __version__ == "0.1.0"
    assert report["verdict"] == "covered"
    containers = cast(list[dict[str, object]], report["containers"])
    assert set(containers[0]) == {"name", "image", "project", "running", "mounts"}
    mounts = cast(list[dict[str, object]], containers[0]["mounts"])
    assert set(mounts[0]) == {"type", "name", "source", "destination", "rw", "status", "covered_by"}
    assert mounts[0]["status"] == "covered"
    findings = cast(list[dict[str, object]], report["findings"])
    assert set(findings[0]) == {"code", "severity", "container", "mount", "message"}


def test_cli_text_no_env_leak(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    inspect, include = write_inputs(tmp_path)
    secret = "synthetic-secret-only-in-env"
    Path(inspect).write_text(
        json.dumps([inspect_record(env=[f"PASSWORD={secret}"])]), encoding="utf-8"
    )
    assert main(["--inspect", inspect, "--include", include]) == 0
    captured = capsys.readouterr()
    assert secret not in captured.out + captured.err
    assert "1 data mounts: 1 covered, 0 not covered, 0 partly, 0 skipped" in captured.out
    assert captured.out.rstrip().endswith("ALL COVERED")


def test_cli_verbose_restores_text_findings_and_leaves_json_unchanged(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    inspect, include = write_inputs(tmp_path)
    Path(inspect).write_text(
        json.dumps([inspect_record(), inspect_record(name="/cache", source="/cache")]),
        encoding="utf-8",
    )
    skip = tmp_path / "skip.txt"
    skip.write_text("/cache\n", encoding="utf-8")
    args = ["--inspect", inspect, "--include", include, "--skip", str(skip)]
    assert main(args) == 0
    text = capsys.readouterr().out
    assert "covered /srv/app -> /backup/app [include:/srv]" in text
    assert "skipped /cache -> /backup/app" in text
    assert "INFO COVERED" not in text
    assert "INFO SKIPPED" not in text
    assert main([*args, "--verbose"]) == 0
    verbose = capsys.readouterr().out
    assert "INFO COVERED" in verbose
    assert "INFO SKIPPED" in verbose
    assert text.splitlines()[-2:] == verbose.splitlines()[-2:]
    assert main([*args, "--json"]) == 0
    normal_json = json.loads(capsys.readouterr().out)
    assert main([*args, "--json", "--verbose"]) == 0
    assert json.loads(capsys.readouterr().out) == normal_json
    assert {finding["code"] for finding in normal_json["findings"]} == {"COVERED", "SKIPPED"}


def test_stdin_inspect(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _, include = write_inputs(tmp_path)
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps([inspect_record()])))
    assert main(["--inspect", "-", "--include", include, "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["verdict"] == "covered"


@pytest.mark.parametrize(
    "argv",
    [[], ["--live", "--inspect", "x"], ["--inspect"], ["--unknown", "sensitive-value"]],
)
def test_usage_errors_exit_three_without_echoing_args(
    argv: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(argv) == 3
    captured = capsys.readouterr()
    assert not captured.out
    assert "sensitive-value" not in captured.err


@pytest.mark.parametrize("flag", ["--help", "--version"])
def test_help_and_version_exit_zero(flag: str, capsys: pytest.CaptureFixture[str]) -> None:
    assert main([flag]) == 0
    assert capsys.readouterr().out


def test_unreadable_inspect_and_invalid_json_exit_three(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    inspect, include = write_inputs(tmp_path)
    assert main(["--inspect", str(tmp_path / "missing"), "--include", include]) == 3
    capsys.readouterr()
    Path(inspect).write_text('{"secret": "synthetic-secret"', encoding="utf-8")
    assert main(["--inspect", inspect, "--include", include]) == 3
    captured = capsys.readouterr()
    assert "synthetic-secret" not in captured.out + captured.err


def test_cli_requires_coverage_source(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    inspect, _ = write_inputs(tmp_path)
    assert main(["--inspect", inspect]) == 3
    assert "Nothing describes your backup" in capsys.readouterr().err


def test_cli_exclude_and_skip_options(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    inspect, include = write_inputs(tmp_path)
    exclude = tmp_path / "exclude.txt"
    skip = tmp_path / "skip.txt"
    exclude.write_text("/srv\n", encoding="utf-8")
    skip.write_text("/srv/app\n", encoding="utf-8")
    args = ["--inspect", inspect, "--include", include, "--exclude", str(exclude), "--json"]
    assert main(args) == 2
    assert json.loads(capsys.readouterr().out)["summary"]["not_covered"] == 1
    assert main([*args, "--skip", str(skip)]) == 0
    assert json.loads(capsys.readouterr().out)["summary"]["skipped"] == 1


def test_cli_no_offen_disables_detection(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    inspect, include = write_inputs(tmp_path)
    Path(inspect).write_text(
        json.dumps(
            [inspect_record(), inspect_record(name="/backup", image="offen/docker-volume-backup")]
        ),
        encoding="utf-8",
    )
    assert main(["--inspect", inspect, "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["summary"]["data_mounts"] == 1
    assert main(["--inspect", inspect, "--no-offen", "--include", include, "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["summary"]["data_mounts"] == 2


def test_live_only_runs_read_only_commands(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _, include = write_inputs(tmp_path)
    calls: list[list[str]] = []

    def fake_run(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append(argv)
        assert kwargs == {"capture_output": True, "text": True, "check": True, "timeout": 60}
        if argv == ["docker", "ps", "-aq"]:
            return subprocess.CompletedProcess(argv, 0, "abc123\ndef456\n", "")
        assert argv == ["docker", "inspect", "abc123", "def456"]
        return subprocess.CompletedProcess(argv, 0, json.dumps([inspect_record()]), "")

    monkeypatch.setattr(subprocess, "run", fake_run)
    assert main(["--live", "--include", include, "--json"]) == 0
    assert len(calls) == 2
    assert json.loads(capsys.readouterr().out)["summary"]["covered"] == 1


def test_live_empty_inventory_does_not_call_inspect(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_run(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        assert argv == ["docker", "ps", "-aq"]
        return subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setattr(subprocess, "run", fake_run)
    assert live_inspect() == "[]"


@pytest.mark.parametrize(
    "failure",
    [
        FileNotFoundError("synthetic-secret"),
        subprocess.CalledProcessError(1, ["docker", "ps"], stderr="synthetic-secret"),
        subprocess.TimeoutExpired(["docker", "ps"], 60, output="synthetic-secret"),
    ],
)
def test_live_failure_is_safe_exit_three(
    failure: Exception,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _, include = write_inputs(tmp_path)

    def fake_run(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        raise failure

    monkeypatch.setattr(subprocess, "run", fake_run)
    assert main(["--live", "--include", include]) == 3
    captured = capsys.readouterr()
    assert "Docker" in captured.err
    assert "synthetic-secret" not in captured.out + captured.err


def test_live_rejects_option_like_ids(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_run(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        assert argv == ["docker", "ps", "-aq"]
        return subprocess.CompletedProcess(argv, 0, "--help", "")

    monkeypatch.setattr(subprocess, "run", fake_run)
    with pytest.raises(InputError, match="invalid container IDs"):
        live_inspect()


def test_text_groups_projects_sorts_names_and_shows_statuses() -> None:
    report = audit(
        [
            container(bind("/missing"), name="z", project="home"),
            container(bind("/srv/app"), name="b", project="home", running=False),
            container(bind("/srv/partial"), name="a", project="home"),
            container(bind("/cache"), name="helper", project=None),
        ],
        include=["/srv"],
        exclude=["/srv/partial/cache"],
        skip=["/cache"],
    )
    text = text_report(report)
    assert text.count("\nhome\n") == 1
    assert "(no project)" in text
    assert text.index("  a (") < text.index("  b (") < text.index("  z (")
    for word in ("covered", "NOT COVERED", "partly", "skipped"):
        assert word in text
    assert text.index("ERROR NOT_COVERED") < text.index("WARNING PARTLY_COVERED")
    assert text.index("WARNING PARTLY_COVERED") < text.index("INFO ")
    assert "INFO STOPPED_CONTAINER" in text
    assert "INFO COVERED" not in text
    assert "INFO SKIPPED" not in text
    assert text.rstrip().endswith("GAPS FOUND")


def test_text_keeps_other_information_and_does_not_mutate_findings() -> None:
    report = Report(
        findings=[
            Finding("COVERED", "info", "app", "/srv/app", "Covered by include:/srv."),
            Finding("SKIPPED", "info", "cache", "/cache", "Skipped."),
            Finding("NO_DATA_MOUNTS", "info", "web", None, "Check stateless app."),
            Finding("STOPPED_CONTAINER", "info", "old", None, "Stopped; data checked."),
        ]
    )
    before = report.json()
    text = text_report(report)
    assert "INFO COVERED" not in text
    assert "INFO SKIPPED" not in text
    assert "INFO NO_DATA_MOUNTS" in text
    assert "INFO STOPPED_CONTAINER" in text
    verbose = text_report(report, verbose=True)
    for finding in report.findings:
        assert f"INFO {finding.code}" in verbose
    assert report.json() == before


def test_warning_text_verdict() -> None:
    report = Report(
        findings=[Finding("STALE_INCLUDE", "warning", None, "/old", "Check this path.")]
    )
    assert text_report(report).rstrip().endswith("CHECK THESE")
