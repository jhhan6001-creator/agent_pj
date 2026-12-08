"""사내 공용(Tier 1) · 직군별(Tier 3) 문서 일괄 RAG 적재 CLI (명세서 v0.3 6장).

    python scripts/ingest_company_kb.py --dry-run     # 적재 대상 목록만 확인 (API 비용 0)
    python scripts/ingest_company_kb.py               # 새 파일/바뀐 파일만 적재
    python scripts/ingest_company_kb.py --force       # 전부 다시 적재

폴더 규칙
- workspace/_company_kb/**                    → tier=company, project_id=GLOBAL, domain=general
- workspace/_domain_kb/{hw|fw|me|regulatory}/** → tier=domain,  project_id=GLOBAL, domain=폴더명
이미 적재한 파일은 data/ingest_manifest.json 의 SHA-256 해시로 알아보고 건너뛴다.
주의: Slack 봇(run.py)이 켜져 있으면 Qdrant 로컬 저장소가 잠겨 있으므로 봇을 끄고 실행한다.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.config import Settings, load_settings  # noqa: E402

SUPPORTED = {".pdf", ".pptx", ".md", ".txt"}
DOMAIN_FOLDERS = ("hw", "fw", "me", "regulatory")
GLOBAL = "GLOBAL"


@dataclass
class KBFile:
    path: Path
    tier: str
    domain: str
    key: str          # manifest 키 (workspace 기준 상대경로, / 구분)
    sha256: str = ""
    status: str = ""  # new | changed | unchanged


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def kb_dirs(settings: Settings) -> tuple[Path, Path]:
    return settings.workspace_dir / "_company_kb", settings.workspace_dir / "_domain_kb"


def ensure_kb_dirs(settings: Settings) -> None:
    company, domain = kb_dirs(settings)
    company.mkdir(parents=True, exist_ok=True)
    for d in DOMAIN_FOLDERS:
        (domain / d).mkdir(parents=True, exist_ok=True)


def _files_under(folder: Path) -> list[Path]:
    if not folder.exists():
        return []
    return sorted(p for p in folder.rglob("*")
                  if p.is_file() and p.suffix.lower() in SUPPORTED and not p.name.startswith(("~$", ".")))


def scan(settings: Settings) -> list[KBFile]:
    company, domain_root = kb_dirs(settings)
    out: list[KBFile] = []

    def key(p: Path) -> str:
        return p.relative_to(settings.workspace_dir).as_posix()

    for p in _files_under(company):
        out.append(KBFile(p, "company", "general", key(p)))
    for d in DOMAIN_FOLDERS:
        for p in _files_under(domain_root / d):
            out.append(KBFile(p, "domain", d, key(p)))
    return out


def manifest_path(settings: Settings) -> Path:
    return settings.data_dir / "ingest_manifest.json"


def load_manifest(settings: Settings) -> dict[str, Any]:
    path = manifest_path(settings)
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}


def save_manifest(settings: Settings, manifest: dict[str, Any]) -> None:
    path = manifest_path(settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def classify(files: list[KBFile], manifest: dict[str, Any], force: bool = False) -> list[KBFile]:
    for f in files:
        f.sha256 = sha256_of(f.path)
        prev = manifest.get(f.key)
        if prev is None:
            f.status = "new"
        elif prev.get("sha256") != f.sha256 or force:
            f.status = "changed" if prev.get("sha256") != f.sha256 else "forced"
        else:
            f.status = "unchanged"
    return files


def is_qdrant_locked_error(exc: BaseException) -> bool:
    text = str(exc).lower()
    return "already accessed by another instance" in text or ("lock" in text and "qdrant" in text)


async def ingest(settings: Settings, files: list[KBFile], manifest: dict[str, Any],
                 service: Any = None, echo=print) -> dict[str, int]:
    """대상 파일을 RagService 로 직접 적재. 성공할 때마다 manifest 를 저장해 중간에 끊겨도 이어서 할 수 있다."""
    from mcp_servers.rag_server import RagService

    own = service is None
    service = service or RagService(settings)
    counts = {"ingested": 0, "failed": 0, "skipped": 0}
    try:
        for i, f in enumerate(files, start=1):
            if f.status == "unchanged":
                counts["skipped"] += 1
                continue
            echo(f"[{i}/{len(files)}] 적재 중: {f.key} (tier={f.tier}, domain={f.domain})")
            t0 = time.time()
            try:
                res = await service.ingest_document(str(f.path), f.tier, GLOBAL, f.domain)
            except Exception as exc:  # noqa: BLE001
                if is_qdrant_locked_error(exc):
                    raise
                counts["failed"] += 1
                echo(f"   ✗ 실패: {exc}")
                continue
            manifest[f.key] = {
                "sha256": f.sha256, "tier": f.tier, "domain": f.domain,
                "pages": res.get("pages"), "chunks": res.get("chunks"),
                "ingested_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            }
            save_manifest(settings, manifest)
            counts["ingested"] += 1
            echo(f"   ✓ {res.get('pages')}쪽 / {res.get('chunks')}청크 ({time.time() - t0:.1f}초)")
    finally:
        if own:
            service.close()
    return counts


def main(argv: Optional[list[str]] = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description="사내 공용/직군별 문서 일괄 RAG 적재")
    ap.add_argument("--dry-run", action="store_true", help="적재하지 않고 대상 목록만 출력")
    ap.add_argument("--force", action="store_true", help="이미 적재한 파일도 다시 적재")
    ap.add_argument("--mock", action="store_true", help="API 키 없이 모의 임베딩으로 실행")
    ap.add_argument("--env", default=None, help=".env 파일 경로")
    args = ap.parse_args(argv)

    settings = load_settings(args.env, mock=args.mock)
    settings.ensure_dirs()
    ensure_kb_dirs(settings)
    company, domain_root = kb_dirs(settings)
    manifest = load_manifest(settings)
    files = classify(scan(settings), manifest, force=args.force)

    print(f"사내 공용 폴더 : {company}")
    print(f"직군별 폴더    : {domain_root}\\{{hw,fw,me,regulatory}}")
    if not files:
        print("\n적재할 파일이 없습니다. 위 폴더에 PDF/PPTX/MD/TXT 파일을 넣고 다시 실행하세요.")
        return 0
    label = {"new": "신규", "changed": "변경", "forced": "강제", "unchanged": "건너뜀"}
    print(f"\n대상 파일 {len(files)}개")
    for f in files:
        print(f"  [{label[f.status]}] {f.key}  (tier={f.tier}, domain={f.domain})")
    todo = [f for f in files if f.status != "unchanged"]
    print(f"\n적재 예정 {len(todo)}개 / 이미 적재되어 건너뜀 {len(files) - len(todo)}개")
    if args.dry_run:
        print("(--dry-run: 실제 적재는 하지 않았습니다)")
        return 0
    if not todo:
        print("새로 적재할 파일이 없습니다. 다시 적재하려면 --force 를 붙이세요.")
        return 0

    try:
        counts = asyncio.run(ingest(settings, files, manifest))
    except Exception as exc:  # noqa: BLE001
        if is_qdrant_locked_error(exc):
            print("\n⚠ 지식 저장소(Qdrant)가 다른 프로그램에서 사용 중입니다.\n"
                  "  Slack 봇(python run.py)이나 다른 CLI 창을 먼저 끄고(Ctrl+C) 다시 실행하세요.")
            return 2
        raise
    print(f"\n완료: 적재 {counts['ingested']}개, 실패 {counts['failed']}개, 건너뜀 {counts['skipped']}개")
    print(f"기록 파일: {manifest_path(settings)}")
    return 1 if counts["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
