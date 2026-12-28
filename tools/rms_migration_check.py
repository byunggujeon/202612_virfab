"""Compare an existing DB snapshot before/after additive RMS installation. Never update source."""

import hashlib
import sqlite3
import tempfile
from pathlib import Path

from virfab.store import Store


def fingerprint(path):
    out = {}
    with sqlite3.connect(path) as db:
        for table in (
            "runs",
            "catalog",
            "commands",
            "events",
            "physical",
            "samples",
            "audit",
            "accounts",
            "checkpoints",
            "analyses",
            "notebook",
        ):
            if not db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
            ).fetchone():
                continue
            h = hashlib.sha256()
            count = 0
            for row in db.execute(f"SELECT * FROM {table} ORDER BY rowid"):
                count += 1
                for value in row:
                    b = value if isinstance(value, bytes) else repr(value).encode()
                    h.update(len(b).to_bytes(8, "little"))
                    h.update(b)
            out[table] = count, h.digest()
    return out


def verify(source):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "copy.db"
        with (
            sqlite3.connect(Path(source).resolve().as_uri() + "?mode=ro", uri=True) as src,
            sqlite3.connect(path) as dest,
        ):
            src.backup(dest)
        before = fingerprint(path)
        Store(path)
        store = Store(path)
        assert before == fingerprint(path)
        with store.connect() as db:
            for (name,) in db.execute("SELECT id FROM runs"):
                store.load(db, name)
        print("PASS", {k: count for k, (count, _) in before.items()})


if __name__ == "__main__":
    import sys

    verify(sys.argv[1])
