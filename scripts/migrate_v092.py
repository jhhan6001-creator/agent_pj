"""python scripts/migrate_v092.py [--env PATH] [--check]"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.config import load_settings
from core.db_v092_migration import check, migrate


def main() -> None:
    parser = argparse.ArgumentParser(description="RD-AX v0.92 DB 마이그레이션")
    parser.add_argument("--env")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    db = load_settings(args.env).db_path
    if not args.check:
        print(json.dumps(migrate(db), ensure_ascii=False))
    print(json.dumps(check(db), ensure_ascii=False))


if __name__ == "__main__":
    main()
