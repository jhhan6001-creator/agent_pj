"""v0.7 DB 마이그레이션 (명세서 v0.7 5장).

    python scripts/migrate_v07.py           # 백업 → 컬럼/테이블 추가 → 결과 출력
    python scripts/migrate_v07.py --check   # 바꾸지 않고 현재 상태만 출력

하는 일
1. data/backups/blackboard_before_v0.7_YYYYMMDD_HHMMSS.db 백업 (처음 한 번)
2. projects 에 lifecycle_stage · track_type · project_code · brief_json 컬럼 추가 (기존 과제는 ACTIVE · integrated_poc)
3. research_evidences · improvement_proposals · golden_cases · slack_names 테이블 생성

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
from core.db_v07_migration import check, migrate  # noqa: E402

STAGE_LABEL = {"INCUBATING": "탐색방", "ACTIVE": "정식 과제", "ARCHIVED": "보관"}


def print_check(info: dict) -> None:
    print(f"DB: {info.get('db')}  (스키마 버전 {info.get('version', '-')}, v0.7 = 8)")
    if info.get("missing_columns"):
        print(f"  ! 아직 없는 컬럼: {', '.join(info['missing_columns'])}")
    if info.get("missing_tables"):
        print(f"  ! 아직 없는 테이블: {', '.join(info['missing_tables'])}")
    for p in info.get("projects", []):
        print(f"  {STAGE_LABEL.get(p['lifecycle_stage'], p['lifecycle_stage']):<6} {p['track_type']:<18} "
              f"{p['project_code'] or '-':<11} {p['project_id']}")
    for t, label in (("research_evidences", "근거"), ("improvement_proposals", "개선 제안"), ("golden_cases", "모범 과제")):
        if f"{t}_count" in info:
            print(f"  {label} {info[f'{t}_count']}건")


def main(argv: Optional[list[str]] = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description="rd-ax-core v0.7 DB 마이그레이션")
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
        print(f"[완료] v0.7 마이그레이션: {res['db']}")
        if res["backup"]:
            print(f"   백업: {res['backup']}")
        if res["added_columns"]:
            print(f"   추가한 컬럼: {', '.join(res['added_columns'])}")
        if res["created_tables"]:
            print(f"   만든 테이블: {', '.join(res['created_tables'])}")
    else:
        print(f"[완료] 이미 v0.7 구조입니다 ({res['db']})")
    print()
    print_check(check(settings.db_path))
    return 0


if __name__ == "__main__":
    sys.exit(main())
