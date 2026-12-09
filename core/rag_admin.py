"""RAG DB 정화 & 카테고리 관리 서비스 (명세서 v0.6 5.2 → v0.61 2.1 에서 rag_server 로 통합).

v0.61: 예전에는 별도 MCP 서버(rd_rag_admin, 8007)였지만, Qdrant Local 폴더(data/qdrant_local)를 두 프로세스가
동시에 열면 `Storage folder is already accessed` 로 죽기 때문에 RAG 정화 도구를 모두 rd_rag(8001) 안으로 옮겼다.
이 클래스는 본체(FastAPI 관리자 화면)가 rd_rag 도구를 부를 때 쓰는 얇은 래퍼다. Qdrant 는 절대 직접 열지 않는다.

- get_rag_category_stats()                     : tier × category 별 문서 · 청크 · 격리 · 히트 수
- list_rag_documents(tier, category, status)   : 카탈로그 문서 목록 (SQLite rag_catalog)
- inspect_document_chunks(doc_id)              : 청크 원문 · 페이지 번호 · 메타데이터
- update_chunk_text(doc_id, chunk_id, text)    : 잘못 파싱된 청크 수정 → 그 청크만 재임베딩 Upsert
- quarantine_or_delete_document(doc_id, action): quarantine(검색 제외) | restore | delete_permanent
- set_document_category(doc_id, category)      : 카테고리 수동 지정
"""
from __future__ import annotations

from typing import Any, Awaitable, Callable, Optional

from .config import Settings
from .ops_store import RAG_CATEGORIES, RAG_TIERS, OpsStore

RagCall = Callable[[str, dict[str, Any]], Awaitable[Any]]
ACTIONS = ("quarantine", "restore", "delete_permanent")
TIER_LABELS = {"company": "사내 공용 (규제·과거 PPT)", "project": "프로젝트별 (테스트리포트·논문·회의록)",
               "domain": "직군별 (데이터시트·소재)"}


class RagAdminService:
    def __init__(self, settings: Settings, ops: Optional[OpsStore] = None, rag_call: Optional[RagCall] = None):
        self.settings = settings
        settings.ensure_dirs()
        self.ops = ops or OpsStore(settings.db_path)
        self._rag_call = rag_call

    async def _call(self, tool: str, args: dict[str, Any]) -> Any:
        if self._rag_call is None:
            raise RuntimeError("RAG 서버 호출 함수가 없습니다.")
        return await self._rag_call(tool, args)

    async def get_rag_category_stats(self, sync: bool = True, include_test: bool = False) -> dict[str, Any]:
        synced: Any = None
        if sync:
            try:
                synced = await self._call("sync_rag_catalog", {})
            except Exception as exc:  # noqa: BLE001  RAG 서버가 꺼져 있어도 마지막 카탈로그로 보여준다
                synced = {"error": str(exc)}
        stats = self.ops.rag_stats(include_test=include_test)
        stats["sync"] = synced
        stats["tier_labels"] = TIER_LABELS
        return stats

    def list_rag_documents(self, tier: str = "", category: str = "", status: str = "",
                           include_test: bool = False) -> list[dict[str, Any]]:
        return self.ops.list_rag_docs(tier=tier or None, category=category or None, status=status or None,
                                      include_test=include_test)

    async def inspect_document_chunks(self, doc_id: str) -> list[dict[str, Any]]:
        from .mcp_response import EnvelopeError, unwrap_items

        try:  # v0.62: rd_rag 조회 도구는 JSON Envelope 로 답한다
            return unwrap_items(await self._call("inspect_document_chunks", {"doc_id": doc_id}))
        except EnvelopeError as exc:
            raise ValueError(str(exc)) from exc

    async def update_chunk_text(self, doc_id: str, chunk_id: str, corrected_text: str) -> dict[str, Any]:
        return await self._call("update_chunk_text",
                                {"doc_id": doc_id, "chunk_id": chunk_id, "corrected_text": corrected_text})

    async def quarantine_or_delete_document(self, doc_id: str, action: str) -> dict[str, Any]:
        if action not in ACTIONS:
            raise ValueError(f"action 은 {ACTIONS} 중 하나입니다.")
        return await self._call("set_document_status", {"doc_id": doc_id, "action": action})

    def set_document_category(self, doc_id: str, category: str) -> dict[str, Any]:
        row = self.ops.set_rag_category(doc_id, category)
        if row is None:
            raise ValueError(f"문서를 찾을 수 없습니다: {doc_id}")
        return row


__all__ = ["RagAdminService", "RAG_CATEGORIES", "RAG_TIERS", "ACTIONS", "TIER_LABELS"]
