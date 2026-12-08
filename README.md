# docker-backup-audit

Find Docker volumes and bind mounts your backup misses.

Back up your Docker apps, but unsure whether that includes the database volume
or the new uploads folder? This command compares your containers' data mounts
with the host paths your backup covers and with offen/docker-volume-backup
mounts. It lists gaps before you need a restore. It never changes containers,
volumes or backup settings, and never opens files inside data mounts.

A covered result describes the backup configuration you supplied. It does not
check backup repositories, prove a scheduled job ran, or replace a restore test.

## Install

Requires Python 3.10 or newer. There are no runtime dependencies. From this
repository:

```console
python -m pip install .
```

Or straight from GitHub, without cloning:

```console
python -m pip install git+https://github.com/sethboyd09/docker-backup-audit.git@v0.1.0
```

The [v0.1.0 release](https://github.com/sethboyd09/docker-backup-audit/releases/tag/v0.1.0) also has a wheel you can install with `pip install <file>.whl`.

For development:

```console
python -m pip install -e ".[dev]"
ruff format --check .
ruff check .
mypy --strict src tests
pytest -q tests
python -I conformance/make_cases.py
python -I conformance/run.py
```

## Run on your Docker server

Write the host paths you actually back up into `include.txt`, then run:

```console
docker-backup-audit --live --include include.txt
docker-backup-audit --live --include include.txt --exclude exclude.txt --skip skip.txt
docker-backup-audit --live --json
python -m docker_backup_audit --live --include include.txt
```

`--live` needs access to the Docker CLI and daemon. It runs only `docker ps -aq`
and `docker inspect` with container IDs, including stopped containers. It uses
no shell and makes no Docker changes. With no containers it audits an empty
inventory; supply an include file to describe your backup.

Without `--include`, an offen/docker-volume-backup container must describe the
backup. Use `--no-offen` to disable that detection and audit using your include
file alone. With detection disabled, the backup container's mounts are checked
like any other container's mounts.

## Use an exported inspect file

On the server, export the containers you want to check. For example, in a POSIX
shell:

```sh
umask 077
docker inspect web database backup > inspect.json
```

Replace those names with your own containers, including the backup container
if you use offen. Export all relevant containers so that the audit can compare
their mounts. Then, on the server or another computer:

```console
docker-backup-audit --inspect inspect.json --include include.txt
docker-backup-audit --inspect inspect.json --include include.txt --json
docker-backup-audit --inspect - --include include.txt < inspect.json
```

**Docker inspect output contains environment secrets**, often including database
passwords and API keys. Keep exports private, transfer them securely, and do
not attach them to public issues. The audit ignores unrelated environment
variables and never prints the environment. Reports still contain container
names, image names and local paths; review them before sharing.

## Include, exclude and skip files

Each UTF-8 file has one host path or glob per line. Blank lines are ignored,
`#` starts a comment, surrounding whitespace is stripped, and a trailing `/`
is ignored. Paths are interpreted as Linux/POSIX paths even when the audit
runs on another OS. No paths are opened, expanded by a shell or resolved
through symlinks.

Example `include.txt` for a Restic backup:

```text
# Host paths supplied to the backup job
/srv/compose
/var/lib/docker/volumes
```

Example `exclude.txt`:

```text
/srv/compose/web/cache
```

Example `skip.txt` for data you deliberately do not back up:

```text
/srv/media
temporary_cache
```

The last entry matches a volume name. Skip entries can match host source paths
or volume names. Include and exclude entries refer to host source paths,
including the `Source` path reported by Docker for a named volume.

For the literal paths above, the backup job and audit can share the lists:

```console
restic backup --files-from include.txt --exclude-file exclude.txt
docker-backup-audit --live --include include.txt --exclude exclude.txt --skip skip.txt
```

The audit also accepts globs such as `/var/lib/docker/volumes/project_*` or
`/srv/app?`. They use case-sensitive `fnmatch` against a whole path and its
parents; `*` can match `/`. Confirm your backup program's own glob rules before
sharing lists containing patterns. The tool does not parse Restic, Borg, Kopia
or rsync configuration.

A parent include covers its children: `/data` covers `/data/app`, but never
`/database`. An exclude overrides a matching include. Excluding a child of a
mount makes that mount partly covered; the report names the exclusions.
Globs rooted inside a mount also flag possible partial coverage without
listing files. A skip takes priority over coverage findings and records your
choice; an anonymous-volume warning can still accompany it.

## Offen and databases

Detection recognizes the `offen/docker-volume-backup` repository with registry
prefixes, tags or digests. Data mounted into it beneath `BACKUP_SOURCES`
(comma-separated, default `/backup`) describes coverage. The same volume name
is covered; for binds, the backup must mount the same host path or a parent.
The backup container's own mounts do not count as application data mounts.

`BACKUP_EXCLUDE_REGEXP` is checked against the destination inside the backup
container, including the mapped destination of an application's child bind.
An invalid regular expression is an input error. Matching uses Python regular
expressions; regexes requiring a different engine may need adjustment. The
audit cannot inspect individual files excluded below a volume's root.
Host exclude files apply to include-based coverage; a separate offen backup
can still cover those paths.

Copying files while a database runs can produce an unusable backup. Covered
database mounts receive `DATABASE_LIVE_COPY` unless the container is currently
stopped, has a `docker-volume-backup.archive-pre` label, or has a
`docker-volume-backup.stop-during-backup` label matching a covering offen
container's `BACKUP_STOP_DURING_BACKUP_LABEL` (default `true`). Label presence
does not prove a dump succeeded or the stop hook ran. An include file alone
cannot establish that a database is stopped during your backup.

Recognized image repository basenames are `postgres`, `mysql`, `mariadb`,
`mongo`, `redis`, `valkey`, `influxdb`, `couchdb`, `clickhouse`, `timescaledb`
and `postgis`, including namespaced repositories such as
`ghcr.io/immich-app/postgres`.

## Findings and output

Text output groups containers by Compose project, sorts them by name, and
shows each data mount as `covered`, `NOT COVERED`, `partly` or `skipped`.
Findings follow in error, warning and information order, then mount counts
and `ALL COVERED`, `CHECK THESE` or `GAPS FOUND`.
Text omits the `COVERED` and `SKIPPED` information findings by default because
the mount lines already show those statuses and coverage sources. Add
`--verbose` to include them. Other information findings remain visible.

| Finding | Meaning and next step |
|---|---|
| `NOT_COVERED` | A writable data mount has no coverage. Add it to the backup or explicitly skip it. |
| `NOT_COVERED_READONLY` | A read-only input has no coverage. Confirm its original copy is backed up elsewhere. |
| `PARTLY_COVERED` | Child paths are excluded. Review the named exclusions. |
| `ANONYMOUS_VOLUME` | A 64-hex volume name is easy to lose when recreating containers. Give it an explicit name. |
| `DATABASE_LIVE_COPY` | Database files may be copied while running. Arrange a dump or a stop during backup. |
| `NO_DATA_MOUNTS` | A running container has no data mounts. Check whether it should be stateless. |
| `SKIPPED` | You explicitly chose not to back up this mount. |
| `COVERED` | The report identifies an include path or offen container covering the mount. |
| `STALE_INCLUDE` | A literal include has no relationship to Docker data mounts. Check for renamed mounts; it may still protect non-Docker files. Suppressed when there is no data to protect or all mounts are skipped. |
| `OFFEN_SOURCE_UNUSED` | An offen source has no application mount using it. Check for old volumes or renamed mounts. |
| `STOPPED_CONTAINER` | This container is stopped; its data mounts are still checked. |

Only volume and bind mounts count as data. System/device mounts beneath
`/proc`, `/sys`, `/dev`, `/run` and `/var/run`, standard host identity/time files,
and files named `docker.sock` are ignored. Read-only mounts count too. Windows
containers, Swarm and Kubernetes are outside this version's scope.

`--json` emits one document with `tool`, `version`, `containers`, `findings`,
`summary` and `verdict`. JSON always includes every finding; `--verbose` has
no effect on JSON output. Summary counts describe mounts, so one mount with
several findings is counted once. Mount statuses are `covered`, `not_covered`,
`partly` and `skipped`; `covered_by` lists strings such as `include:/srv` and
`offen:backup`. Verdicts are `covered`, `check` and `gaps`. Input errors go to
stderr and exit 3, including in JSON mode.

| Exit code | Meaning |
|---|---|
| 0 | All data mounts covered or skipped; information findings only |
| 1 | Warnings, with no uncovered writable mount |
| 2 | At least one uncovered writable mount |
| 3 | Usage/input error, unreadable or invalid inspect JSON, Docker unavailable, or no backup coverage source |

## Tested with

Checked on 2026-12-08 with `--live` against the three newest Docker Engine
releases, each paired with a different recent offen/docker-volume-backup
release. Every combination gave the same correct result: a volume backed up by
offen and a bind mount in the include file were covered, an unlisted bind mount
was reported, and an anonymous volume was flagged.

| Docker Engine | offen/docker-volume-backup | Result |
|---|---|---|
| 29.10.1 | v2.51.0 | correct, exit 2 |
| 29.9.3 | v2.50.2 | correct, exit 2 |
| 29.8.2 | v2.49.3 | correct, exit 2 |

Also run on a real Debian 13 server with Docker 29.8.1 and 18 data mounts.
Python 3.10 through 3.13.

## Privacy

There are no uploads or telemetry. Saved-file audits run offline; `--live`
uses your configured Docker CLI connection. Only the three offen environment
settings described above are interpreted, and only on recognized backup
containers. Raw inspect data, other environment values and Docker stderr are
excluded from reports and error messages. No data files are read or copied.

MIT licensed. Copyright (c) 2026 Seth Boyd.
