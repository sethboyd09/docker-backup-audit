# Implementation handoff

Author: **Codex (OpenAI)**. Local date: 2026-12-07.

The Owner requested the third backup checker, implemented against the complete
`docs/SPEC.md` and Claude (Anthropic)'s independent `conformance/make_cases.py`
and `conformance/run.py`. The sibling `../ha-backup-check` supplied the package
layout, build/dev pins, Ruff rules, mypy strict setting and documentation tone.
The parent AGENTS.md, vault Working Rules, latest development-log entries and
project-idea notes were consulted.

Delivered:

- A standard-library-only Python 3.10+ package, version 0.1.0, with console and
  module entry points; separate input, path, offen, audit, model and report modules.
- Include/exclude/skip matching, normalized POSIX ancestry, system-mount
  filtering, all specified findings, text/JSON reports and exit codes.
- Read-only live inspection using only list-argv Docker ps and inspect calls.
  Reports use separate data classes without environment fields. Docker errors
  and malformed-input errors do not echo raw input or stderr.
- Unit tests for every finding code, path boundaries, patterns, precedence,
  database coordination, image detection, CLI output and stubbed live commands.
- README, SECURITY, Python 3.10/3.13 Ubuntu CI, and `SPEC_NOTES.md` documenting
  conformance/spec discrepancies and interpretation limits.

Verification performed: native Ruff from the sibling environment ran
`ruff format --check .` and `ruff check .`, both successfully. Source and test
logic were reviewed against each conformance case. No Python, mypy, pytest,
conformance generator/runner, package build or live Docker command was run,
as the Owner explicitly reserved Python execution for Claude. No git commands
were used, no sub-agents were started, no plugins were installed, and
`conformance/` was not edited. Shell work used PowerShell; `rg` was unavailable,
so reads used native PowerShell commands. A broad parent-directory file search
encountered access-denied directories; subsequent reads used explicit paths.

Remaining verification: Claude should install `.[dev]`, run mypy, pytest and
the two independent conformance commands, and return any failures. CI contains
the complete requested check sequence.

Vault follow-up: this repository-local handoff records actions and limitations
because the shared vault log and project notes are outside the writable root.
They were not modified. The vault's Python tidy and phone-notification helpers
were not run because Python execution was prohibited for this task. A later
authorized vault update can reference this file without copying inspect data.

## Text-report polish — 2026-12-07, Codex (OpenAI)

Owner requested two presentation fixes after reporting Claude's checks green
and live runs correct. Docker's default text now omits only `COVERED` and
`SKIPPED` information findings; `--verbose` restores them. JSON uses the same
unfiltered report. Updated README, specification notes and tests for default
and verbose text, unchanged JSON, other information findings and report
immutability. The existing severity-order test now includes a stopped container
so its information-order assertion remains meaningful.

Used cmd.exe reads, Node.js static inspection and apply_patch. No git, Python,
PowerShell or runtime checks; no plugins or conformance edits. Runtime checks
are left to Claude as requested. Shared development log and project-ideas note
updated in the current writable vault. Python vault tidy and notification
helper were not run under the Owner's execution restriction.
