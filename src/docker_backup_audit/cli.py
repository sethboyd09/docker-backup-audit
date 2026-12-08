from __future__ import annotations

import argparse
import json
import sys
from typing import NoReturn

from . import __version__
from .audit import audit
from .errors import InputError
from .inspect import live_inspect, parse_inspect, read_inspect
from .paths import read_patterns
from .report import text_report


class Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        # argparse may echo arbitrary input. Keep usage failures free of it.
        raise InputError("Invalid arguments; use --help for usage.")


def _parser() -> Parser:
    parser = Parser(description="Find Docker volumes and bind mounts your backup misses.")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--live", action="store_true", help="inspect all containers using Docker")
    source.add_argument(
        "--inspect", metavar="FILE", help="saved docker inspect JSON array; - for stdin"
    )
    parser.add_argument("--include", metavar="FILE", help="host paths your backup covers")
    parser.add_argument("--exclude", metavar="FILE", help="host paths your backup excludes")
    parser.add_argument(
        "--skip", metavar="FILE", help="paths or volume names you chose not to back up"
    )
    parser.add_argument("--no-offen", action="store_true", help="disable offen backup detection")
    parser.add_argument("--json", action="store_true", help="print a JSON report")
    parser.add_argument(
        "--verbose", action="store_true", help="include COVERED and SKIPPED findings in text"
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def main(argv: list[str] | None = None) -> int:
    try:
        args = _parser().parse_args(argv)
        include = read_patterns(args.include) if args.include is not None else None
        exclude = read_patterns(args.exclude)
        skip = read_patterns(args.skip)
        text = live_inspect() if args.live else read_inspect(args.inspect)
        containers = parse_inspect(text, no_offen=bool(args.no_offen))
        report = audit(containers, include=include, exclude=exclude, skip=skip)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 3
    except InputError as exc:
        print(str(exc), file=sys.stderr)
        return 3
    except KeyboardInterrupt:
        print("Audit interrupted.", file=sys.stderr)
        return 3
    print(
        json.dumps(report.json(), ensure_ascii=True)
        if args.json
        else text_report(report, verbose=args.verbose)
    )
    return report.exit_code
