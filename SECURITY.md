# Security

docker-backup-audit reads Docker inspect metadata and local path-list files.
It never restores, modifies or deletes containers, volumes, backup settings or
data. It does not open files inside mounts, follow their symlinks or examine
backup repositories. There are no runtime dependencies, uploads or telemetry.

`--live` invokes only `docker ps -aq` and `docker inspect`, with argument lists
and no shell. Container IDs are validated before inspection. The configured
Docker CLI may connect to a remote daemon; Docker connection and authentication
settings remain the CLI's responsibility. Each command has a 60-second timeout.
Raw stdout is parsed in memory, and Docker stderr and subprocess exception
contents are never printed.

Docker inspect exports contain environment secrets. Keep exports private and
do not attach real exports to public issues. Only `BACKUP_SOURCES`,
`BACKUP_STOP_DURING_BACKUP_LABEL` and `BACKUP_EXCLUDE_REGEXP` are interpreted,
and only for recognized offen containers when detection is enabled. Other
environment values are discarded, never added to report objects, and never
printed. Labels used for stop coordination are not reported; archive-pre
commands are reduced to label presence, without retaining the command.
Inspect JSON necessarily exists in process memory while being parsed. The
tool does not save a copy, create temporary data files, or execute hooks.

Reports contain container names, images, Compose projects, volume names,
mount paths and coverage paths. These metadata fields are supplied by your
input and may themselves be sensitive. Review reports before sharing. Input
errors use fixed descriptions instead of quoting malformed JSON, settings,
file contents or arbitrary command-line values.

Inspect JSON and path lists are buffered in memory. There is no hard input
size limit, container count limit, or regex evaluation timeout. Regular
expressions from offen settings use Python's regex engine. Use inputs you
control; this tool does not promise resource isolation for hostile JSON or
expensive regexes. Path comparisons are lexical POSIX comparisons; they cannot
verify symlink targets, individual excluded files, backup job execution or
whether a database dump succeeded. A covered result describes configuration,
not a successful restore.

Report vulnerabilities privately to the maintainer using GitHub's **Security**
tab and **Report a vulnerability** where available. Use synthetic inspect
data and remove passwords, API keys, private paths and configuration details
from reports. Do not attach real inspect exports to public issues.
