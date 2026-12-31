#!/usr/bin/env bash
set -euo pipefail
# Run on a staged or approved VPS with the existing deployment lock held.
[[ $# == 2 ]] || { echo 'Usage: backup-sqlite.sh STATE_DIRECTORY BACKUP_DIRECTORY' >&2; exit 2; }
umask 077
python3.12 - "$@" <<'PY'
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

source, target = (Path(item).resolve(strict=True) for item in sys.argv[1:])
if source == target:
    raise SystemExit("Source and backup must differ")
for name in ("ai-review.db", "runtime.db", "pattern-paper.db"):
    database = source / name
    if not database.is_file():
        continue
    output = target / name
    with output.open("xb"):
        pass
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as src:
        with closing(sqlite3.connect(output)) as dst:
            src.backup(dst)
            if dst.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise SystemExit(f"Integrity check failed for {name}")
    print(f"Verified SQLite backup of {name}")
PY
