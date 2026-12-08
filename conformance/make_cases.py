"""Write docker-backup-audit conformance cases (docker inspect JSON + coverage files + expectations).

Written by Claude (Anthropic) independently of the implementation.
Run: python -I conformance/make_cases.py
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
CASES = HERE / "cases"
SECRET = "SuperSecretDbPassw0rd!"
ANON = "3f9c2b1e8d7a6c5b4a39281706f5e4d3c2b1a09f8e7d6c5b4a3928170605f4e3"


def vol(name: str, dest: str, rw: bool = True) -> dict[str, Any]:
    return {"Type": "volume", "Name": name, "Source": f"/var/lib/docker/volumes/{name}/_data",
            "Destination": dest, "Driver": "local", "Mode": "z", "RW": rw, "Propagation": ""}


def bind(src: str, dest: str, rw: bool = True) -> dict[str, Any]:
    return {"Type": "bind", "Source": src, "Destination": dest, "Mode": "", "RW": rw, "Propagation": "rprivate"}


def tmpfs(dest: str) -> dict[str, Any]:
    return {"Type": "tmpfs", "Source": "", "Destination": dest, "Mode": "", "RW": True, "Propagation": ""}


def ctr(name: str, image: str, mounts: list[dict[str, Any]], *, project: str | None = "app",
        running: bool = True, labels: dict[str, str] | None = None, env: list[str] | None = None) -> dict[str, Any]:
    lab = dict(labels or {})
    if project:
        lab["com.docker.compose.project"] = project
        lab["com.docker.compose.service"] = name
    return {
        "Id": (name.encode().hex() * 8)[:64],
        "Name": f"/{name}",
        "State": {"Status": "running" if running else "exited", "Running": running},
        "Config": {"Image": image, "Labels": lab,
                   "Env": (env or []) + [f"POSTGRES_PASSWORD={SECRET}", "PATH=/usr/bin"]},
        "Mounts": mounts,
    }


def offen(mounts: list[dict[str, Any]], env: list[str] | None = None, name: str = "backup") -> dict[str, Any]:
    return ctr(name, "offen/docker-volume-backup:v2.43.0", mounts + [bind("/var/run/docker.sock", "/var/run/docker.sock", False)],
               env=env)


CASE_LIST: dict[str, dict[str, Any]] = {}


def case(name: str, containers: list[dict[str, Any]], *, include: list[str] | None = None,
         exclude: list[str] | None = None, skip: list[str] | None = None, args: list[str] | None = None,
         **expect: Any) -> None:
    CASE_LIST[name] = {"containers": containers, "include": include, "exclude": exclude, "skip": skip,
                       "args": args or [], "expect": expect}


# expect: exit, verdict, required [[code, container|None, mount|None]], forbidden (same, None = any),
# contains {code: text}, summary {...}

WEB = ctr("web", "nginx:1.27", [bind("/srv/app/html", "/usr/share/nginx/html", False), bind("/srv/app/uploads", "/uploads")])
DB = ctr("db", "postgres:17", [vol("app_db", "/var/lib/postgresql/data")])

case("all_covered_include", [WEB, ctr("cache", "busybox", [vol("app_cache", "/cache")])],
     include=["/srv/app", "/var/lib/docker/volumes"],
     exit=0, verdict="covered",
     required=[["COVERED", "web", "/srv/app/uploads"], ["COVERED", "cache", "app_cache"]],
     summary={"data_mounts": 3, "covered": 3, "not_covered": 0})

case("volume_not_covered", [WEB, DB], include=["/srv/app"],
     exit=2, verdict="gaps", required=[["NOT_COVERED", "db", "app_db"]],
     forbidden=[["NOT_COVERED", "web", None]])

case("bind_not_covered_prefix_trap", [ctr("app", "ghcr.io/x/app:1", [bind("/database/files", "/files")])],
     include=["/data"], exit=2, required=[["NOT_COVERED", "app", "/database/files"]])

case("readonly_not_covered_is_warning", [ctr("web", "nginx", [bind("/opt/conf/nginx.conf", "/etc/nginx/nginx.conf", False)])],
     include=["/srv"], exit=1, verdict="check",
     required=[["NOT_COVERED_READONLY", "web", "/opt/conf/nginx.conf"]], forbidden=[["NOT_COVERED", None, None]])

case("exclude_wins", [ctr("app", "x/app", [bind("/srv/app/db", "/db")])],
     include=["/srv"], exclude=["/srv/app/db"], exit=2, required=[["NOT_COVERED", "app", "/srv/app/db"]])

case("partly_covered", [ctr("app", "x/app", [bind("/srv/app", "/app")])],
     include=["/srv"], exclude=["/srv/app/cache"], exit=1,
     required=[["PARTLY_COVERED", "app", "/srv/app"]], contains={"PARTLY_COVERED": "/srv/app/cache"})

case("glob_include", [ctr("a", "x/a", [vol("proj_data", "/data")]), ctr("b", "x/b", [vol("other_data", "/data")])],
     include=["/var/lib/docker/volumes/proj_*"], exit=2,
     required=[["COVERED", "a", "proj_data"], ["NOT_COVERED", "b", "other_data"]])

case("skip_by_choice", [ctr("jellyfin", "jellyfin/jellyfin:12.4", [bind("/DATA/Media/Movies", "/media/movies"),
                                                                   bind("/DATA/AppData/jellyfin/config", "/config")])],
     include=["/DATA/AppData"], skip=["/DATA/Media"], exit=0,
     required=[["SKIPPED", "jellyfin", "/DATA/Media/Movies"], ["COVERED", "jellyfin", "/DATA/AppData/jellyfin/config"]],
     summary={"skipped": 1, "covered": 1})

case("skip_volume_by_name", [ctr("a", "x/a", [vol("big_cache", "/c")])], include=["/srv"], skip=["big_cache"],
     exit=0, required=[["SKIPPED", "a", "big_cache"]])

case("system_paths_ignored", [ctr("agent", "portainer/agent", [bind("/var/run/docker.sock", "/var/run/docker.sock"),
                                                              bind("/etc/localtime", "/etc/localtime", False),
                                                              bind("/dev/net/tun", "/dev/net/tun"),
                                                              bind("/proc", "/host/proc", False),
                                                              tmpfs("/tmp"),
                                                              bind("/srv/agent", "/data")])],
     include=["/srv"], exit=0, summary={"data_mounts": 1, "covered": 1})

case("anonymous_volume", [ctr("redis", "redis:7", [vol(ANON, "/data")])], include=["/var/lib/docker/volumes"],
     exit=1, required=[["ANONYMOUS_VOLUME", "redis", ANON], ["COVERED", "redis", ANON]])

case("database_live_copy", [DB], include=["/var/lib/docker/volumes"], exit=1,
     required=[["DATABASE_LIVE_COPY", "db", "app_db"]])

case("database_registry_prefixed", [ctr("pg", "docker.io/library/postgres:16-alpine", [bind("/srv/pg", "/var/lib/postgresql/data")]),
                                     ctr("immich_pg", "ghcr.io/immich-app/postgres:14-vectorchord0.4.3", [bind("/srv/ipg", "/var/lib/postgresql/data")])],
     include=["/srv"], exit=1,
     required=[["DATABASE_LIVE_COPY", "pg", "/srv/pg"], ["DATABASE_LIVE_COPY", "immich_pg", "/srv/ipg"]])

case("offen_covers_volume", [DB, offen([vol("app_db", "/backup/app_db", False)])],
     exit=1, required=[["COVERED", "db", "app_db"], ["DATABASE_LIVE_COPY", "db", "app_db"]],
     forbidden=[["NOT_COVERED", None, None]], contains={"COVERED": "backup"})

case("offen_stop_label_ok",
     [ctr("db", "postgres:17", [vol("app_db", "/var/lib/postgresql/data")],
          labels={"docker-volume-backup.stop-during-backup": "true"}),
      offen([vol("app_db", "/backup/app_db", False)])],
     exit=0, verdict="covered", forbidden=[["DATABASE_LIVE_COPY", None, None]])

case("offen_custom_stop_label",
     [ctr("db", "mariadb:11", [vol("m", "/var/lib/mysql")], labels={"docker-volume-backup.stop-during-backup": "true"}),
      offen([vol("m", "/backup/m", False)], env=["BACKUP_STOP_DURING_BACKUP_LABEL=service1"])],
     exit=1, required=[["DATABASE_LIVE_COPY", "db", "m"]])

case("offen_archive_pre_ok",
     [ctr("db", "mysql:8", [vol("m", "/var/lib/mysql")],
          labels={"docker-volume-backup.archive-pre": "/bin/sh -c 'mysqldump --all-databases > /backup/dump.sql'"}),
      offen([vol("m", "/backup/m", False)])],
     exit=0, forbidden=[["DATABASE_LIVE_COPY", None, None]])

case("offen_bind_parent", [ctr("app", "x/app", [bind("/srv/app/data", "/data")]), offen([bind("/srv/app", "/backup/app", False)])],
     exit=0, required=[["COVERED", "app", "/srv/app/data"]])

case("offen_outside_sources", [ctr("app", "x/app", [vol("v", "/data")]), offen([vol("v", "/elsewhere/v", False)])],
     exit=2, required=[["NOT_COVERED", "app", "v"]])

case("offen_custom_sources", [ctr("app", "x/app", [vol("v", "/data")]),
                              offen([vol("v", "/archive/v", False)], env=["BACKUP_SOURCES=/archive"])],
     exit=0, required=[["COVERED", "app", "v"]])

case("offen_exclude_regexp", [ctr("app", "x/app", [vol("v", "/data")]),
                              offen([vol("v", "/backup/v", False)], env=["BACKUP_EXCLUDE_REGEXP=^/backup/v$"])],
     exit=2, required=[["NOT_COVERED", "app", "v"]])

case("offen_unused_source", [ctr("app", "x/app", [vol("v", "/data")]), offen([vol("v", "/backup/v", False), vol("old_vol", "/backup/old", False)])],
     exit=1, required=[["OFFEN_SOURCE_UNUSED", "backup", "old_vol"]])

case("no_offen_flag", [ctr("app", "x/app", [vol("v", "/data")]), offen([vol("v", "/backup/v", False)])],
     include=["/srv"], args=["--no-offen"], exit=2, required=[["NOT_COVERED", "app", "v"]])

case("stale_include", [WEB], include=["/srv/app", "/srv/old_app"], exit=1,
     required=[["STALE_INCLUDE", None, "/srv/old_app"]], forbidden=[["STALE_INCLUDE", None, "/srv/app"]])

case("include_parent_not_stale", [WEB], include=["/srv"], exit=0, forbidden=[["STALE_INCLUDE", None, None]])

case("no_data_mounts", [ctr("helper", "my/helper", [])], include=["/srv"], exit=0,
     required=[["NO_DATA_MOUNTS", "helper", None]])

case("stopped_container_still_checked", [ctr("old", "x/old", [vol("old_data", "/d")], running=False)], include=["/srv"],
     exit=2, required=[["NOT_COVERED", "old", "old_data"], ["STOPPED_CONTAINER", "old", None]],
     forbidden=[["NO_DATA_MOUNTS", None, None]])

case("trailing_slash_and_comments", [WEB], include=["# my restic paths", "", "/srv/app/"], exit=0,
     forbidden=[["NOT_COVERED", None, None], ["NOT_COVERED_READONLY", None, None]])

case("usage_no_coverage_source", [WEB], exit=3)

CASE_LIST["usage_bad_json"] = {"raw": "{not json", "include": ["/srv"], "args": [], "expect": {"exit": 3}}
CASE_LIST["usage_not_array"] = {"raw": json.dumps({"Name": "/x"}), "include": ["/srv"], "args": [], "expect": {"exit": 3}}


def main() -> int:
    if CASES.exists():
        shutil.rmtree(CASES)
    CASES.mkdir()
    for name, c in CASE_LIST.items():
        d = CASES / name
        d.mkdir()
        body = c["raw"] if "raw" in c else json.dumps(c["containers"], indent=2)
        (d / "inspect.json").write_text(body, encoding="utf-8")
        args = ["--inspect", "inspect.json", *c["args"]]
        for kind in ("include", "exclude", "skip"):
            if c.get(kind):
                (d / f"{kind}.txt").write_text("\n".join(c[kind]) + "\n", encoding="utf-8")
                args += [f"--{kind}", f"{kind}.txt"]
        (d / "case.json").write_text(json.dumps({"args": args, **c["expect"]}, indent=2), encoding="utf-8")
    print(len(CASE_LIST), "cases")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
