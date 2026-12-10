"""v0.62 상위 Tier(company / domain) 공통 시드 지식 적재기 (명세서 v0.62 5.2).

    python scripts/seed_knowledge.py            # 시드 문서 복사 + 지식창고 적재 (이미 적재했으면 건너뜀)
    python scripts/seed_knowledge.py --force    # 다시 적재
    python scripts/seed_knowledge.py --dry-run  # 무엇을 할지만 출력

시드 문서 2종 (원본: assets/seed_kb/ → workspace 로 복사, workspace 쪽 파일이 이미 있으면 덮어쓰지 않음)
1. workspace/_company_kb/seed_k_fda_beauty_boundary.md        → tier=company, project_id=GLOBAL, domain=general
2. workspace/_domain_kb/regulatory/seed_skin_thermal_safety.md → tier=domain,  project_id=GLOBAL, domain=regulatory

적재는 rd_rag MCP 서버를 통해 한다. 24시간 모드(supervisor)가 켜져 있으면 HTTP(8001)로 붙고, 꺼져 있으면
서버를 잠깐 띄워 적재한다. 그래서 Qdrant 잠금 충돌 없이 켜 둔 상태에서 그대로 실행해도 된다.
이미 적재한 파일은 data/ingest_manifest.json 의 SHA-256 해시로 알아보고 건너뛴다
(scripts/ingest_company_kb.py 와 같은 기록 파일이라 서로 중복 적재하지 않는다).
"""
from __future__ import annotations

import argparse
import asyncio
import shutil
import sys
import time
from pathlib import Path
from typing import Any, Optional

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.config import Settings, load_settings  # noqa: E402
from scripts.ingest_company_kb import load_manifest, save_manifest, sha256_of  # noqa: E402

SEED_ROOT = ROOT / "assets" / "seed_kb"
GLOBAL = "GLOBAL"
# (assets 기준 상대 경로, tier, domain)
SEEDS: tuple[tuple[str, str, str], ...] = (
    ("_company_kb/seed_k_fda_beauty_boundary.md", "company", "general"),
    ("_domain_kb/regulatory/seed_skin_thermal_safety.md", "domain", "regulatory"),
)


def copy_seeds(settings: Settings, overwrite: bool = False) -> list[dict[str, Any]]:
    """assets/seed_kb → workspace. 팀이 workspace 쪽을 고쳤을 수 있으므로 기본은 덮어쓰지 않는다."""
    out = []
    for rel, tier, domain in SEEDS:
        src = SEED_ROOT / rel
        dest = settings.workspace_dir / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        copied = False
        if overwrite or not dest.exists():
            shutil.copyfile(src, dest)
            copied = True
        out.append({"key": rel, "path": dest, "tier": tier, "domain": domain, "copied": copied})
    return out


async def seed(settings: Settings, *, force: bool = False, gateway: Any = None, echo=print) -> dict[str, Any]:
    from core.mcp_client import MCPGateway

    manifest = load_manifest(settings)
    items = copy_seeds(settings)
    result: dict[str, Any] = {"ingested": [], "skipped": [], "failed": []}
    own = gateway is None
    gw = gateway or MCPGateway(settings)
    try:
        for it in items:
            digest = sha256_of(it["path"])
            prev = manifest.get(it["key"])
            if not force and prev and prev.get("sha256") == digest:
                result["skipped"].append(it["key"])
                echo(f"  [건너뜀] {it['key']} (이미 적재됨)")
                continue
            echo(f"  [적재] {it['key']}  (tier={it['tier']}, domain={it['domain']})")
            try:
                res = await gw.ingest_document(str(it["path"]), it["tier"], GLOBAL, it["domain"])
            except Exception as exc:  # noqa: BLE001
                result["failed"].append({"key": it["key"], "error": str(exc)})
                echo(f"     ✗ 실패: {exc}")
                continue
            manifest[it["key"]] = {"sha256": digest, "tier": it["tier"], "domain": it["domain"],
                                   "pages": res.get("pages"), "chunks": res.get("chunks"), "seed": True,
                                   "ingested_at": time.strftime("%Y-%m-%d %H:%M:%S")}
            save_manifest(settings, manifest)
            result["ingested"].append({"key": it["key"], "chunks": res.get("chunks")})
            echo(f"     ✓ {res.get('chunks')}청크 적재")
        try:  # 카탈로그 동기화 (관리자 화면 RAG 맵에 바로 보이도록)
            await gw.call("rag", "sync_rag_catalog", {})
        except Exception:  # noqa: BLE001
            pass
    finally:
        if own:
            await gw.close()
    return result


def main(argv: Optional[list[str]] = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description="상위 Tier 공통 시드 지식 적재 (v0.62)")
    ap.add_argument("--force", action="store_true", help="이미 적재했어도 다시 적재")
    ap.add_argument("--dry-run", action="store_true", help="적재하지 않고 계획만 출력")
    ap.add_argument("--mock", action="store_true", help="API 키 없이 모의 임베딩 (테스트 DB 사용)")
    ap.add_argument("--env", default=None, help=".env 파일 경로")
    args = ap.parse_args(argv)
    settings = load_settings(args.env, mock=True if args.mock else None)
    settings.ensure_dirs()
    print("🌱 상위 Tier 시드 지식 적재 (v0.62)")
    if args.dry_run:
        manifest = load_manifest(settings)
        for rel, tier, domain in SEEDS:
            dest = settings.workspace_dir / rel
            state = "적재됨" if rel in manifest else "미적재"
            print(f"  {rel} → tier={tier}, domain={domain} ({state}, workspace 파일 {'있음' if dest.exists() else '없음'})")
        print("(--dry-run: 아무것도 바꾸지 않았습니다)")
        return 0
    res = asyncio.run(seed(settings, force=args.force))
    print(f"\n완료: 적재 {len(res['ingested'])}건, 건너뜀 {len(res['skipped'])}건, 실패 {len(res['failed'])}건")
    if res["failed"]:
        print("⚠ 실패가 있으면 python scripts/doctor.py 로 RAG 서버(8001) 상태를 확인하세요.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
