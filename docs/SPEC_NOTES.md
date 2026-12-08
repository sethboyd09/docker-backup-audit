# Specification notes

Codex (OpenAI), 2026-12-07. These decisions preserve the independent
Claude (Anthropic) conformance fixtures without editing `conformance/`.

1. **Stale includes with no unskipped data.** The finding table implies that
   every unrelated literal include produces `STALE_INCLUDE`. However,
   `no_data_mounts` and `skip_volume_by_name` require exit 0 even with an
   unrelated `/srv` include. Stale-include checking therefore runs only when
   there is at least one unskipped data mount. Once enabled, it compares
   includes with all data mounts, including skipped ones, in both ancestor
   directions. An explicitly supplied empty include file still describes a
   backup covering no paths; omitting it requires an offen container.

2. **Coverage sources and precedence.** A skip wins over coverage findings;
   anonymous-volume warnings remain independent. Host excludes override host
   includes. A separately covering offen mount can supply complete coverage
   despite a host exclude or partial host include. `--no-offen` disables image
   recognition and settings interpretation, so its mounts become ordinary
   mounts. Recognized backup containers are included in the container list
   with an empty application-data mount list.

3. **Database coordination.** Stop labels suppress `DATABASE_LIVE_COPY` only
   when they match an offen container actually covering that mount. A matching
   label without a covering backup cannot establish stop coordination. A
   currently stopped database cannot be live-copied; an archive-pre label is
   recognized by presence, without reading or reporting its command. Partly
   covered database mounts also receive the live-copy warning when applicable.
   Unused-source checks compare mounts on every other container, including
   system mounts; a regex-excluded child still uses its host source even
   though that child is not covered by the backup.

4. **Globs and regex limits.** Whole-path matching uses case-sensitive Python
   fnmatch semantics, including bracket classes and `*` crossing `/`, applied
   to the source path and each parent. Literal child excludes and glob
   exclusions whose literal directory prefix is inside a mount produce
   `PARTLY_COVERED`. No file enumeration is possible; broader wildcard prefixes
   cannot prove which children exist. Offen regexes use Python `re.search`
   against backup destinations. Child bind sources are mapped to their
   destination within a parent backup bind. Descendant-file regex exclusions
   that do not match a mount destination cannot be inferred from inspect.
   Invalid regexes cause exit 3 without echoing their values.

5. **Input and command errors.** Both parser usage failures and malformed
   inspect structures exit 3. Names and mount paths are normalized without
   filesystem lookups. Docker diagnostics identify the failed read-only
   command, its exit code and checks to try; raw Docker stderr is suppressed
   because it can contain sensitive data. `--live` uses only `docker ps -aq`
   and `docker inspect`, as the Owner requested, without `volume inspect`.

6. **Tooling scope.** Ruff inherits the sibling's rules and pins but targets
   Python 3.10. `conformance/` is excluded from formatting/linting because it
   is independently owned, has a different existing format, and must not be
   edited. Its generators and runner are executed separately in CI.

7. **Owner text-report polish (2026-12-07, Codex (OpenAI)).** Default text
   omits only information findings `COVERED` and `SKIPPED`; mount lines already
   show those statuses and coverage sources. `--verbose` restores them. Other
   findings, JSON, summary counts and exit codes retain their behavior.
   This Owner request supersedes the original text-output wording in SPEC.md.
