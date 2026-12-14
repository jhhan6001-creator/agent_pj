"""Offline migration. Re-embed original, possibly corrected chunks without rerunning vision."""
import argparse
import asyncio
from contextlib import closing
from datetime import datetime
from pathlib import Path
import sqlite3
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core.config import load_settings
from core.db_v17_migration import retire_provider
from mcp_servers.rag_server import RagService, rag_doc_id
from qdrant_client.models import PointStruct


async def migrate(settings, *, source=None, apply=False):
    path = Path(settings.qdrant_path)
    if not settings.db_path.is_file():
        raise ValueError("기존 DB 경로를 확인하세요.")
    with closing(sqlite3.connect(settings.db_path)) as db:
        catalog = {r[0]: r[1] for r in db.execute("SELECT doc_id,chunk_count FROM rag_catalog")}
    if catalog and not path.is_dir():
        raise ValueError("Qdrant 원본 경로를 확인하세요.")
    old = RagService(settings)
    target = old.embedder.collection
    sizes = {}
    try:
        names = {c.name for c in old.qdrant.get_collections().collections}
        if source is None:
            candidates = names.intersection({settings.rag_collection, settings.rag_collection + "_openai", target})
            if len(candidates) > 1:
                raise ValueError("여러 컬렉션이 있습니다. --source 로 원본을 지정하세요.")
            source = next(iter(candidates), None)
        if source and source not in names:
            raise ValueError("원본 컬렉션이 없습니다.")
        if names - {source, target}:
            raise ValueError("별도 컬렉션이 있는 저장소는 먼저 분리하세요.")
        if source:
            sizes = {"old_dim": old.qdrant.get_collection(source).config.params.vectors.size,
                     "chunks": old.qdrant.count(source, exact=True).count}
        report = dict(source=source, target=target, documents=len(catalog), new_dim=old.embedder.dim, **sizes)
        if not apply:
            return report
        if source and source != target and target in names and old.qdrant.count(target, exact=True).count:
            raise ValueError("대상 컬렉션에 기존 자료가 있습니다. 원본과 병합 후 다시 실행하세요.")
        if settings.mock_llm and source != target:
            raise ValueError("모의 임베딩으로 운영 데이터 교체를 차단했습니다.")
        if not settings.mock_llm and old.embedder.provider != "openai":
            raise ValueError("OPENAI_API_KEY 설정이 필요합니다.")
        if not source and catalog:
            raise ValueError("카탈로그 원본이 없습니다.")
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        backup = path.with_name(path.name + ".before-v17-" + stamp)
        db_backup = settings.db_path.with_suffix(".before-v17-" + stamp + ".db")
        with closing(sqlite3.connect(settings.db_path)) as db, closing(sqlite3.connect(db_backup)) as copy:
            db.backup(copy)
        staging = Path(tempfile.mkdtemp(prefix=path.name + ".v17-", dir=path.parent))
        from dataclasses import replace
        new = RagService(replace(settings, qdrant_path=staging))
        counts = {}
        try:
            new._ensure_collection()
            offset = None
            while source:
                points, offset = old.qdrant.scroll(source, limit=32, offset=offset, with_payload=True)
                texts = []
                for point in points:
                    p = point.payload
                    doc = rag_doc_id(p["tier"], p["project_id"], p["domain"], p["source_file"])
                    if doc not in catalog or not p.get("text"):
                        raise ValueError("카탈로그에 없는 문서 또는 빈 청크입니다. 원본을 점검하세요.")
                    counts[doc] = counts.get(doc, 0) + 1
                    texts.append(f"[{p['source_file']} p.{p['page_no']}]\n{p['text']}")
                if texts:
                    vectors = await new.embedder.embed(texts)
                    new.qdrant.upsert(target, [PointStruct(id=x.id, vector=v, payload=x.payload)
                                               for x, v in zip(points, vectors, strict=True)])
                if offset is None:
                    break
            if counts != catalog or new.qdrant.count(target, exact=True).count != sum(counts.values()):
                raise ValueError("문서·청크 수 불일치. 원본을 유지합니다.")
        finally:
            new.close()
    finally:
        old.close()
    path.rename(backup)
    try:
        staging.rename(path)
        active = RagService(settings)
        try:
            await active.sync_catalog()
            report["cleanup"] = retire_provider(settings.db_path)
        finally:
            active.close()
    except BaseException:
        if path.exists():
            path.rename(staging)
        backup.rename(path)
        with closing(sqlite3.connect(db_backup)) as copy, closing(sqlite3.connect(settings.db_path)) as db:
            copy.backup(db)
        raise
    return dict(report, backup=str(backup), db_backup=str(db_backup))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source")
    parser.add_argument("--apply", action="store_true", help="Stop all writers first. Embedding incurs API charges.")
    args = parser.parse_args()
    print(asyncio.run(migrate(load_settings(), source=args.source, apply=args.apply)))
