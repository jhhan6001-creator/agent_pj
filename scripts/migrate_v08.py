"""v0.8 DB 마이그레이션 (명세서 v0.8 7장 Step 1).

    python scripts/migrate_v08.py              # 백업 → 탐색방(INCUBATING)→아이디어방(IDEA) · 개인 키/MCP 토큰 표 추가
    python scripts/migrate_v08.py --check      # 바꾸지 않고 현재 상태만 출력
    python scripts/migrate_v08.py --new-key    # .env 에 넣을 CREDENTIAL_MASTER_KEY 새 값 출력 (저장은 직접)
    python scripts/migrate_v08.py --show-key   # 지금 쓰는 파일 키(data/secrets/credential_master.key) 출력

프로그램이 시작될 때도 자동으로 실행되므로, 이 스크립트는 결과 확인용이다.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.config import load_settings  # noqa: E402
from core.db_v08_migration import check, migrate  # noqa: E402

STAGE_LABEL = {"IDEA": "아이디어방", "INCUBATING": "탐색방(옛 이름)", "ACTIVE": "정식 과제", "ARCHIVED": "보관"}


def print_check(info: dict) -> None:
    print(f"DB: {info.get('db')}  (스키마 버전 {info.get('version', '-')}, v0.8 = 9)")
    if info.get("missing_tables"):
        print(f"  ! 아직 없는 테이블: {', '.join(info['missing_tables'])}")
    if info.get("missing_columns"):
        print(f"  ! 아직 없는 컬럼: {', '.join(info['missing_columns'])}")
    for stage, n in (info.get("lifecycle_counts") or {}).items():
        print(f"  {STAGE_LABEL.get(stage, stage)}: {n}건")
    print(f"  팀원 개인 API 키: {info.get('credentials_count', 0)}개 · 개인 MCP 토큰: {info.get('mcp_tokens_count', 0)}개")


def main(argv: Optional[list[str]] = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description="rd-ax-core v0.8 DB 마이그레이션")
    ap.add_argument("--env", default=None)
    ap.add_argument("--check", action="store_true", help="바꾸지 않고 현재 상태만 출력")
    ap.add_argument("--new-key", action="store_true", help="새 CREDENTIAL_MASTER_KEY 값 출력")
    ap.add_argument("--show-key", action="store_true", help="지금 쓰는 파일 키 출력 (.env 로 옮길 때)")
    args = ap.parse_args(argv)
    settings = load_settings(args.env)
    if args.new_key:
        from cryptography.fernet import Fernet

        print("아래 한 줄을 .env 에 추가하세요 (이미 개인 키가 등록돼 있다면 바꾸지 마세요 — 다시 등록해야 합니다):\n")
        print(f"CREDENTIAL_MASTER_KEY={Fernet.generate_key().decode()}")
        return 0
    if args.show_key:
        if os.getenv("CREDENTIAL_MASTER_KEY", "").strip():
            print("이미 .env 의 CREDENTIAL_MASTER_KEY 를 쓰고 있습니다.")
            return 0
        path = Path(settings.data_dir) / "secrets" / "credential_master.key"
        if not path.exists():
            print("아직 파일 키가 없습니다 (프로그램을 한 번 켜면 생깁니다).")
            return 0
        print("아래 한 줄을 .env 에 추가하면 data 폴더를 옮겨도 개인 키가 유지됩니다:\n")
        print(f"CREDENTIAL_MASTER_KEY={path.read_text(encoding='utf-8').strip()}")
        return 0
    settings.ensure_dirs()
    if args.check:
        print_check(check(settings.db_path))
        return 0
    res = migrate(settings.db_path)
    if res["changed"]:
        print(f"[완료] v0.8 마이그레이션: {res['db']}")
        if res["backup"]:
            print(f"   백업: {res['backup']}")
        if res["renamed_ideas"]:
            print(f"   탐색방 → 아이디어방: {res['renamed_ideas']}건")
        if res["created_tables"]:
            print(f"   만든 테이블: {', '.join(res['created_tables'])}")
    else:
        print(f"[완료] 이미 v0.8 구조입니다 ({res['db']})")
    print()
    print_check(check(settings.db_path))
    return 0


if __name__ == "__main__":
    sys.exit(main())
