import os
import hashlib
import sqlite3
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(os.getenv("TANGSHU_DATA") or Path(__file__).resolve().parents[1] / "data")


@contextmanager
def connection():
    ROOT.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(ROOT / "library.sqlite3", timeout=10)
    db.row_factory = sqlite3.Row
    try:
        with db:
            db.execute("""CREATE TABLE IF NOT EXISTS assets (
                id INTEGER PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL,
                path TEXT UNIQUE NOT NULL, category TEXT NOT NULL, tags TEXT NOT NULL,
                body TEXT NOT NULL, created TEXT DEFAULT (datetime('now','localtime'))
            )""")
            if db.execute("PRAGMA user_version").fetchone()[0] == 0:
                db.execute("BEGIN IMMEDIATE")
                if db.execute("PRAGMA user_version").fetchone()[0] == 0:
                    for field in ("project", "structure", "location", "severity", "notes", "digest"):
                        db.execute(f"ALTER TABLE assets ADD COLUMN {field} TEXT NOT NULL DEFAULT ''")
                    for row in db.execute("SELECT id,path FROM assets"):
                        file = ROOT / row["path"]
                        if file.is_file():
                            digest = hashlib.sha256(file.read_bytes()).hexdigest()
                            db.execute("UPDATE assets SET digest=? WHERE id=?", (digest, row["id"]))
                    db.execute("CREATE INDEX asset_digest ON assets(kind,digest)")
                    db.execute("PRAGMA user_version=1")
                db.commit()
            yield db
    finally:
        db.close()


def query(sql, args=()):
    with connection() as db:
        return [dict(row) for row in db.execute(sql, args)]


def update_labels(asset_id, category, tags):
    with connection() as db:
        db.execute("""UPDATE assets SET category=?, tags=?
                      WHERE id=? AND kind!='documents'""",
                   (category.strip() or "未分类", tags.strip(), asset_id))
