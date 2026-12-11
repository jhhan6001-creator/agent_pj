"""v0.85 DB 마이그레이션 (명세서 v0.85 7장 Step 1).

    python scripts/migrate_v085.py           # 백업 → project_bottlenecks(병목·지연) · worker_prefs(개인 구독 워커) 표 추가
    python scripts/migrate_v085.py --check   # 바꾸지 않고 현재 상태만 출력

프로그램이 시작될 때도 자동으로 실행되므로, 이 스크립트는 결과 확인용이다.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.config import load_settings  # noqa: E402
from core.db_v085_migration import check, migrate  # noqa: E402

STATUS_LABEL = {"open": "진행 중", "escalated": "팀장 개입 필요", "resolved": "해소됨"}


def print_check(info: dict) -> None:
    if not info.get("exists", True):
        print(f"DB 가 아직 없습니다: {info.get('db')} (프로그램을 한 번 켜면 만들어집니다)")
        return
    print(f"DB: {info.get('db')}  (스키마 버전 {info.get('version', '-')}, v0.85 = 10)")
    if info.get("missing_tables"):
        print(f"  ! 아직 없는 테이블: {', '.join(info['missing_tables'])}")
    counts = info.get("bottleneck_counts") or {}
    print("  병목·지연: " + (" · ".join(f"{STATUS_LABEL.get(k, k)} {v}건" for k, v in counts.items()) or "0건"))


def main(argv: Optional[list[str]] = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description="rd-ax-core v0.85 DB 마이그레이션")
    ap.add_argument("--env", default=None)
    ap.add_argument("--check", action="store_true", help="바꾸지 않고 현재 상태만 출력")
    args = ap.parse_args(argv)
    settings = load_settings(args.env)
    settings.ensure_dirs()
    if args.check:
        print_check(check(settings.db_path))
        return 0
    res = migrate(settings.db_path)
    if res["changed"]:
        print(f"[완료] v0.85 마이그레이션: {res['db']}")
        if res["backup"]:
            print(f"   백업: {res['backup']}")
        if res["created_tables"]:
            print(f"   만든 테이블: {', '.join(res['created_tables'])}")
    else:
        print(f"[완료] 이미 v0.85 구조입니다 ({res['db']})")
    print()
    print_check(check(settings.db_path))
    return 0


if __name__ == "__main__":
    sys.exit(main())
