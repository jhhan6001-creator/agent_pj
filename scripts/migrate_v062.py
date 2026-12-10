"""v0.62 DB 마이그레이션 + 기존 데이터 백필 (명세서 v0.62 3.1 / 3.3 / 4.3).

    python scripts/migrate_v062.py           # 백업 → 컬럼 추가 → 테스트 표시 · latest_* 복구 → Qdrant is_test 맞춤
    python scripts/migrate_v062.py --check   # 바꾸지 않고 현재 상태만 출력

하는 일
1. data/backups/blackboard_before_v0.62_YYYYMMDD_HHMMSS.db 백업 (처음 한 번)
2. projects / rag_catalog / execution_events / learned_rules 에 새 컬럼 추가 (이미 있으면 건너뜀)
3. v03_test · pc_mock 같은 테스트 과제와 rf-demo.* 문서를 is_test=1 로 표시 (삭제하지 않음)
4. C0CPYTC12TV 같은 실과제의 최근 실행(latest_run_id · latest_intent · latest_run_status) 복구
5. 지식창고(Qdrant) 청크에도 is_test 표시 (rd_rag 서버를 통해서. 24시간 모드가 켜져 있어도 안전)

프로그램이 시작될 때도 1~4 는 자동으로 실행되므로, 이 스크립트는 결과 확인과 5번(Qdrant) 정리용이다.
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.config import load_settings  # noqa: E402
from core.db_v62_migration import check, migrate  # noqa: E402


def print_check(info: dict) -> None:
    print(f"DB: {info.get('db')}  (스키마 버전 {info.get('version', '-')})")
    if info.get("missing_columns"):
        print(f"  ⚠ 아직 없는 컬럼: {', '.join(info['missing_columns'])}")
    for p in info.get("projects", []):
        tag = "🧪 테스트" if p["is_test"] else "✅ 실과제"
        print(f"  {tag}  {p['project_id']:<24} 최근 실행: {p['latest_run_status'] or '-':<17} {p['latest_run_id']}")
    if "rag_docs" in info:
        print(f"  RAG 문서 {info['rag_docs']}건 중 테스트 문서 {info['rag_test_docs']}건")


async def apply_qdrant_flags(settings) -> Optional[dict]:
    from core.mcp_client import MCPGateway

    gw = MCPGateway(settings)
    try:
        return await gw.call("rag", "apply_test_flags", {})
    finally:
        await gw.close()


def main(argv: Optional[list[str]] = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description="rd-ax-core v0.62 DB 마이그레이션")
    ap.add_argument("--env", default=None)
    ap.add_argument("--check", action="store_true", help="바꾸지 않고 현재 상태만 출력")
    ap.add_argument("--skip-qdrant", action="store_true", help="Qdrant 페이로드 is_test 표시는 건너뜀")
    args = ap.parse_args(argv)
    settings = load_settings(args.env)
    settings.ensure_dirs()
    if args.check:
        print_check(check(settings.db_path))
        return 0

    res = migrate(settings.db_path)
    if res["changed"]:
        print(f"✅ v0.62 마이그레이션 완료: {res['db']}")
        if res["backup"]:
            print(f"   백업: {res['backup']}")
        if res["added_columns"]:
            print(f"   추가한 컬럼: {', '.join(res['added_columns'])}")
        b = res["backfill"]
        print(f"   테스트 과제 표시 {b.get('test_projects', 0)}건 · 테스트 RAG 문서 {b.get('test_rag_docs', 0)}건 · "
              f"최근 실행 복구 {b.get('latest_restored', 0)}건 · 규칙 상태 pending→proposed {b.get('rules_renamed', 0)}건")
    else:
        print(f"✅ 이미 v0.62 구조입니다 ({res['db']})")

    if not args.skip_qdrant:
        print("\n지식창고(Qdrant) 테스트 문서 표시 중...")
        try:
            q = asyncio.run(apply_qdrant_flags(settings))
            print(f"   문서 {q.get('documents', 0)}건 확인 · 테스트 문서 {q.get('marked_test', 0)}건 · "
                  f"갱신 {q.get('updated', 0)}건")
        except Exception as exc:  # noqa: BLE001
            print(f"   ⚠ 건너뜀: {exc}\n   (RAG 서버를 켠 뒤 다시 실행하면 됩니다. 검색은 카탈로그 기준으로도 테스트 문서를 거릅니다)")
    print()
    print_check(check(settings.db_path))
    return 0


if __name__ == "__main__":
    sys.exit(main())
