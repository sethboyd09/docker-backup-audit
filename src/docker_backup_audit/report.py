from __future__ import annotations

from .model import Report

STATUS_WORDS = {
    "covered": "covered",
    "not_covered": "NOT COVERED",
    "partly": "partly",
    "skipped": "skipped",
}
VERDICTS = {"covered": "ALL COVERED", "check": "CHECK THESE", "gaps": "GAPS FOUND"}


def text_report(report: Report, *, verbose: bool = False) -> str:
    lines: list[str] = []
    project: str | None = None
    for container in sorted(report.containers, key=lambda item: (item.project or "", item.name)):
        heading = container.project or "(no project)"
        if heading != project:
            if lines:
                lines.append("")
            lines.append(heading)
            project = heading
        state = "running" if container.running else "stopped"
        lines.append(f"  {container.name} ({container.image}; {state})")
        for mount in container.mounts:
            identifier = mount.name if mount.type == "volume" and mount.name else mount.source
            coverage = f" [{', '.join(mount.covered_by)}]" if mount.covered_by else ""
            lines.append(
                f"    {STATUS_WORDS[mount.status]} {identifier} -> {mount.destination}{coverage}"
            )
    lines.append("")
    for severity in ("error", "warning", "info"):
        for finding in report.findings:
            if (
                not verbose
                and finding.severity == "info"
                and finding.code in {"COVERED", "SKIPPED"}
            ):
                continue
            if finding.severity == severity:
                location = ": ".join(part for part in (finding.container, finding.mount) if part)
                label = f" [{location}]" if location else ""
                lines.append(f"{severity.upper()} {finding.code}{label}: {finding.message}")
    counts = report.summary
    lines.extend(
        [
            "",
            f"{counts['data_mounts']} data mounts: {counts['covered']} covered, "
            f"{counts['not_covered']} not covered, {counts['partly']} partly, "
            f"{counts['skipped']} skipped",
            VERDICTS[report.verdict],
        ]
    )
    return "\n".join(lines)
