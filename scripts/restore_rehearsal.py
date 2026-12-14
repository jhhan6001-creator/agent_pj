"""Validate a backup in a disposable directory without touching production."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import shutil
import sqlite3
import tempfile


def rehearse(backup):
    manifest = json.loads((backup / "backup_manifest.json").read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "restore"
        shutil.copytree(backup, root, ignore=shutil.ignore_patterns(".env"))
        for name, meta in manifest["items"].items():
            if name != ".env" and "skipped" not in meta and not (root / name).exists():
                raise ValueError(f"누락된 백업 항목 {name}")
        with closing(sqlite3.connect((root / "blackboard.db").as_uri() + "?mode=ro", uri=True)) as db:
            if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise ValueError("DB 무결성 오류")
            projects = db.execute("SELECT count(*) FROM projects").fetchone()[0]
        counts = {}
        if (root / "qdrant_local").exists():
            from qdrant_client import QdrantClient
            with closing(QdrantClient(path=str(root / "qdrant_local"))) as client:
                counts = {c.name: client.count(c.name, exact=True).count for c in client.get_collections().collections}
        return {"projects": projects, "vectors": counts, "decryption_checked": False}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("backup", type=Path)
    print(rehearse(parser.parse_args().backup))
