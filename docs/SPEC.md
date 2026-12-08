# docker-backup-audit — specification v0.1

Owner request (2026-12-08): third of three tools. Spec: Claude (Anthropic). Implementation: Codex (OpenAI). Fixtures and conformance: Claude.

## Purpose

Self-hosters back up "their Docker stuff", then discover during a restore that the database volume, the uploads folder or a newly added container was never in the backup. This tool compares **where your containers keep data** with **what your backup actually covers**, and lists what is not covered — before you need it. Read-only: it never changes containers, volumes or backup settings, and never reads file contents.

Evidence (research 2026-12-07): daily Restic backups that skipped the mailbox volume (codn.dev, Mar 2026); Docker docs: `docker export` excludes volumes; offen/docker-volume-backup backs up only what is mounted into it.

## Inputs

```
docker-backup-audit (--live | --inspect FILE) [--include FILE] [--exclude FILE]
                    [--skip FILE] [--no-offen] [--json]
```

- `--live`: run `docker inspect` on all containers (`docker ps -aq`) through the `docker` CLI. Read-only commands only (`ps`, `inspect`, `volume inspect`). If Docker is unreachable: exit 3 with the error.
- `--inspect FILE`: a saved `docker inspect` JSON array (one or more containers). `-` means stdin.
- From each container use **only**: `Name`, `Config.Image`, `Config.Labels`, `State.Running`, `Mounts[]` (`Type`, `Name`, `Source`, `Destination`, `RW`, `Driver`), and for offen containers only the env vars `BACKUP_SOURCES`, `BACKUP_STOP_DURING_BACKUP_LABEL`, `BACKUP_EXCLUDE_REGEXP`. **Every other env var is ignored and never printed** (env holds passwords). Named-volume host paths: `Mounts[].Source` (e.g. `/var/lib/docker/volumes/NAME/_data`).
- `--include FILE`: host paths the backup covers, one per line (what you give restic/borg/kopia/rsync). `#` starts a comment. Trailing `/` ignored. Glob characters `*`, `?` allowed (fnmatch on whole path).
- `--exclude FILE`: host paths/globs the backup excludes (same format). An exclude wins over an include.
- `--skip FILE`: paths/globs (host source path or volume name) the user **chose** not to back up (media libraries, caches). Same format.
- Offen detection (unless `--no-offen`): a container whose image repository is `offen/docker-volume-backup` (any registry prefix, any tag) covers every volume/bind mounted into it at a destination under each of its `BACKUP_SOURCES` (comma-separated, default `/backup`), minus paths matching its `BACKUP_EXCLUDE_REGEXP` (applied to the destination path inside the backup container).
- Coverage needs at least one of `--include` or an offen container. With neither: exit 3 "nothing describes your backup".

## What counts as data

A mount is a **data mount** when all hold:
- `Type` is `volume` or `bind` (ignore `tmpfs`, `npipe`, `image`, `cluster`);
- not a system/device path: source not equal to or under `/proc`, `/sys`, `/dev`, `/run`, `/var/run`, and not `/etc/localtime`, `/etc/timezone`, `/etc/hostname`, `/etc/hosts`, `/etc/resolv.conf`, and not a `docker.sock` file;
- it is not a mount of the offen container itself.

Read-only binds (`RW` false) are data mounts too (config files), but missing coverage for them is a **warning**, not an error: they are inputs the user usually has elsewhere.

## Coverage rules

A data mount is **covered** when:
- (named volume) an offen container mounts the same volume name under its sources; or its `Source` path is under an include path and not excluded;
- (bind) an offen container mounts the same host `Source` (or a parent of it) under its sources; or `Source` is equal to or under an include path and not excluded.
"Under" compares normalised POSIX paths component-wise (`/data/app` is under `/data`, `/database` is not). Globs in include/exclude match the path or any parent of it.

A mount is **partly covered** when it is under an include path but some exclude path is inside it (`/srv/app` included, `/srv/app/db` excluded).

## Findings (the contract)

Finding: `code`, `severity`, `container` (name without leading `/`, or null), `mount` (source path or volume name, or null), `message` (plain English, what to do).

| Code | Severity | When |
|---|---|---|
| `NOT_COVERED` | error | a writable data mount that is not covered and not skipped |
| `NOT_COVERED_READONLY` | warning | a read-only data mount not covered and not skipped |
| `PARTLY_COVERED` | warning | some of the mount is excluded; name the excluded paths |
| `ANONYMOUS_VOLUME` | warning | a `volume` mount whose name is a 64-hex id (no name): lost when the container is recreated with `docker compose down -v` or `--renew-anon-volumes`, and easy to miss in backups. Also emitted alongside coverage findings |
| `DATABASE_LIVE_COPY` | warning | a covered mount of a database container (image repository basename in: postgres, mysql, mariadb, mongo, redis, valkey, influxdb, couchdb, clickhouse, timescaledb, postgis, or any image whose repository ends with `/postgres`) where the file copy may be taken while the database runs. Not emitted when the container has label `docker-volume-backup.stop-during-backup` equal to the offen container's `BACKUP_STOP_DURING_BACKUP_LABEL` (default `true`), or has a `docker-volume-backup.archive-pre` label (a dump runs first) |
| `NO_DATA_MOUNTS` | info | a running container with no data mounts: anything it writes is lost when it is recreated (fine for stateless apps) |
| `SKIPPED` | info | a mount matched `--skip` |
| `COVERED` | info | a data mount is covered (say by what: include path or offen container name) |
| `STALE_INCLUDE` | warning | an include path (non-glob) that no data mount is equal to, under, or a parent of — "backs up nothing Docker uses; renamed or removed?" (only meaningful for Docker data; message says so) |
| `OFFEN_SOURCE_UNUSED` | warning | an offen container mounts a volume/bind under its sources that no other container uses |
| `STOPPED_CONTAINER` | info | a stopped container's data mounts are still checked (say so once per container) |

## Output

Text: one block per compose project (label `com.docker.compose.project`, else "(no project)"), containers sorted by name, each data mount on one line with a status word (`covered`, `NOT COVERED`, `partly`, `skipped`), then findings error → warning → info, then the summary line `N data mounts: A covered, B not covered, C partly, D skipped` and verdict `ALL COVERED` / `CHECK THESE` / `GAPS FOUND`.

JSON: `{"tool":"docker-backup-audit","version":"0.1.0","containers":[{"name","image","project","running","mounts":[{"type","name","source","destination","rw","status","covered_by"}]}],"findings":[...],"summary":{"data_mounts","covered","not_covered","partly","skipped"},"verdict":"covered|check|gaps"}`.

## Exit codes

0 all data mounts covered or skipped (info only) · 1 warnings only · 2 any `NOT_COVERED` error · 3 usage/input error (unreadable or non-array inspect JSON, Docker unreachable, no coverage source).

## Non-goals (v0.1)

Reading backup repositories (restic snapshots, borg archives) to prove files are really there; parsing restic/borg/kopia config files (give us the paths); Swarm/Kubernetes; Windows containers; restoring; checking file contents.

## Packaging

Python ≥ 3.10 (servers run older Pythons: Debian 12 has 3.11, Ubuntu 22.04 has 3.10), **standard library only** (no runtime dependencies), package `docker_backup_audit` under `src/`, console script `docker-backup-audit`, dev: pytest, mypy --strict, ruff (same layout and pins as ../ha-backup-check). MIT, Copyright (c) 2026 Seth Boyd. README search wording: "find Docker volumes and bind mounts your backup misses".
