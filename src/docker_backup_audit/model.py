from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Literal

from . import __version__

Severity = Literal["error", "warning", "info"]
Status = Literal["covered", "not_covered", "partly", "skipped"]


@dataclass(frozen=True)
class Mount:
    type: str
    name: str | None
    source: str
    destination: str
    rw: bool

    @property
    def identifier(self) -> str:
        return self.name if self.type == "volume" and self.name else self.source


@dataclass(frozen=True)
class OffenSettings:
    sources: tuple[str, ...] = ("/backup",)
    stop_label: str = field(default="true", repr=False)
    exclude: re.Pattern[str] | None = field(default=None, repr=False)


@dataclass(frozen=True)
class Container:
    name: str
    image: str
    project: str | None
    running: bool
    mounts: list[Mount]
    stop_label: str | None = field(default=None, repr=False)
    archive_pre: bool = False
    offen: OffenSettings | None = field(default=None, repr=False)


@dataclass(frozen=True)
class Finding:
    code: str
    severity: Severity
    container: str | None
    mount: str | None
    message: str


@dataclass(frozen=True)
class MountResult:
    type: str
    name: str | None
    source: str
    destination: str
    rw: bool
    status: Status
    covered_by: list[str]


@dataclass(frozen=True)
class ContainerResult:
    name: str
    image: str
    project: str | None
    running: bool
    mounts: list[MountResult]


@dataclass
class Report:
    containers: list[ContainerResult] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)

    @property
    def summary(self) -> dict[str, int]:
        mounts = [mount for container in self.containers for mount in container.mounts]
        return {
            "data_mounts": len(mounts),
            "covered": sum(m.status == "covered" for m in mounts),
            "not_covered": sum(m.status == "not_covered" for m in mounts),
            "partly": sum(m.status == "partly" for m in mounts),
            "skipped": sum(m.status == "skipped" for m in mounts),
        }

    @property
    def exit_code(self) -> int:
        if any(f.severity == "error" for f in self.findings):
            return 2
        return 1 if any(f.severity == "warning" for f in self.findings) else 0

    @property
    def verdict(self) -> str:
        return ("covered", "check", "gaps")[self.exit_code]

    def json(self) -> dict[str, object]:
        return {
            "tool": "docker-backup-audit",
            "version": __version__,
            "containers": [asdict(container) for container in self.containers],
            "findings": [asdict(finding) for finding in self.findings],
            "summary": self.summary,
            "verdict": self.verdict,
        }
