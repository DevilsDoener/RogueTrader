"""Verify and install a SQLite snapshot into the stopped portal's volume."""
import argparse
import hashlib
import os
import sqlite3
import sys
import tempfile
from contextlib import closing
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sha256")
    parser.add_argument("--file", type=Path, help="Local snapshot file. By default, read stdin.")
    parser.add_argument(
        "--replace", action="store_true", help="Preserve and replace the old database."
    )
    args = parser.parse_args()
    target = Path("/data/db.sqlite3")
    if target.exists() and not args.replace:
        sys.exit("The target volume already has a database.")

    digest = hashlib.sha256()
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as copy:
        staged = Path(copy.name)
    try:
        stream = args.file.open("rb") if args.file else sys.stdin.buffer
        with stream, staged.open("wb") as copy:
            for chunk in iter(lambda: stream.read(1 << 20), b""):
                digest.update(chunk)
                copy.write(chunk)
            copy.flush()
            os.fsync(copy.fileno())
        if digest.hexdigest() != args.sha256:
            sys.exit("Backup SHA-256 mismatch.")
        with closing(sqlite3.connect(f"{staged.as_uri()}?immutable=1", uri=True)) as db:
            if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                sys.exit("Backup failed PRAGMA integrity_check.")
            if not db.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'django_migrations'"
            ).fetchone():
                sys.exit("Backup is missing the portal migration table.")
        if args.replace:
            recovery = Path(tempfile.mkdtemp(prefix="recovery-", dir=target.parent))
            sidecars = [
                target.with_name(target.name + suffix) for suffix in ("-wal", "-shm", "-journal")
            ]
            for old in [target, *sidecars]:
                if old.exists():
                    os.link(old, recovery / old.name)
            for sidecar in sidecars:
                sidecar.unlink(missing_ok=True)
            print(f"Previous database saved in {recovery}", flush=True)
            staged.replace(target)
        else:
            # Linking is atomic and refuses to replace a newly created database.
            os.link(staged, target)
    finally:
        staged.unlink(missing_ok=True)
    print(f"Backup verified and restored: {target}", flush=True)


if __name__ == "__main__":
    main()
