"""RAG DB 정화 & 카테고리 관리 MCP 서버 (명세서 v0.6 5.2, HTTP 포트 8007).

- get_rag_category_stats()                     : tier × category 별 문서 · 청크 · 격리 · 히트 수
- list_rag_documents(tier, category, status)   : 카탈로그 문서 목록
- inspect_document_chunks(doc_id)              : 청크 원문 · 페이지 번호 · 메타데이터
- update_chunk_text(doc_id, chunk_id, text)    : 잘못 파싱된 청크 수정 → 그 청크만 재임베딩 Upsert
- quarantine_or_delete_document(doc_id, action): quarantine(검색 제외) | restore | delete_permanent
- set_document_category(doc_id, category)      : 카테고리 수동 지정

Qdrant 로컬 저장소는 한 프로세스만 열 수 있으므로, 벡터 작업은 RAG 서버(rd_rag, 8001)의 도구를 호출해서 한다.
카테고리/격리 상태는 SQLite rag_catalog 에 기록된다.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Awaitable, Callable, Literal, Optional

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.config import Settings, load_settings  # noqa: E402
from core.ops_store import RAG_CATEGORIES, RAG_TIERS, OpsStore  # noqa: E402

RagCall = Callable[[str, dict[str, Any]], Awaitable[Any]]
ACTIONS = ("quarantine", "restore", "delete_permanent")


class RagAdminService:
    def __init__(self, settings: Settings, ops: Optional[OpsStore] = None, rag_call: Optional[RagCall] = None,
                 llm: Any = None):
        self.settings = settings
        settings.ensure_dirs()
        self.ops = ops or OpsStore(settings.db_path)
        self._rag_call = rag_call
        self._gateway: Any = None
        self._llm = llm

    async def _call(self, tool: str, args: dict[str, Any]) -> Any:
        if self._rag_call is not None:
            return await self._rag_call(tool, args)
        if self._gateway is None:
            from core.mcp_client import MCPGateway

            # 상주 서버(8007)는 항상 RAG HTTP 서버(8001)를 거친다. stdio 로 따로 띄우면 Qdrant 잠금이 충돌한다.
            self._gateway = MCPGateway(self.settings, transport="http", llm=self._llm)
        return await self._gateway.call("rag", tool, args)

    async def close(self) -> None:
        if self._gateway is not None:
            await self._gateway.close()

    async def get_rag_category_stats(self, sync: bool = True) -> dict[str, Any]:
        synced: Any = None
        if sync:
            try:
                synced = await self._call("sync_rag_catalog", {})
            except Exception as exc:  # noqa: BLE001  RAG 서버가 꺼져 있어도 마지막 카탈로그로 보여준다
                synced = {"error": str(exc)}
        stats = self.ops.rag_stats()
        stats["sync"] = synced
        stats["tier_labels"] = {"company": "사내 공용 (규제·과거 PPT)", "project": "프로젝트별 (테스트리포트·논문·회의록)",
                                "domain": "직군별 (데이터시트·소재)"}
        return stats

    def list_rag_documents(self, tier: str = "", category: str = "", status: str = "") -> list[dict[str, Any]]:
        return self.ops.list_rag_docs(tier=tier or None, category=category or None, status=status or None)

    async def inspect_document_chunks(self, doc_id: str) -> list[dict[str, Any]]:
        return list(await self._call("inspect_document_chunks", {"doc_id": doc_id}) or [])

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


_service: Optional[RagAdminService] = None


def get_service() -> RagAdminService:
    global _service
    if _service is None:
        _service = RagAdminService(load_settings())
    return _service


def set_service(service: Optional[RagAdminService]) -> None:
    global _service
    _service = service


def build_inprocess_service(settings: Settings, llm: Any = None) -> RagAdminService:
    async def call(tool: str, args: dict[str, Any]) -> Any:
        from fastmcp import Client

        from mcp_servers import rag_server

        if rag_server._service is None:
            from mcp_servers.rag_server import RagService

            rag_server.set_service(RagService(settings, llm))
        async with Client(rag_server.mcp) as client:
            res = await client.call_tool(tool, args)
        return res.data if getattr(res, "data", None) is not None else (res.structured_content or {}).get("result")

    return RagAdminService(settings, rag_call=call)


def build_server() -> Any:
    from fastmcp import FastMCP

    mcp = FastMCP("rd-ax-rag-admin")

    @mcp.tool
    async def get_rag_category_stats() -> dict:
        """RAG 카탈로그를 Qdrant 와 동기화한 뒤 tier × category 별 문서 수 · 청크 수 · 격리 수 · 검색 히트 수를 돌려준다."""
        return await get_service().get_rag_category_stats()

    @mcp.tool
    def list_rag_documents(tier: str = "", category: str = "", status: str = "") -> list[dict]:
        """카탈로그 문서 목록. tier: company|project|domain, category: test_report|paper|patent|datasheet|ppt|
        meeting|spec|other, status: active|quarantined (비우면 전체)."""
        return get_service().list_rag_documents(tier, category, status)

    @mcp.tool
    async def inspect_document_chunks(doc_id: str) -> list[dict]:
        """문서의 모든 청크 원문 · 페이지 번호 · 메타데이터 (chunk_id 로 수정)."""
        return await get_service().inspect_document_chunks(doc_id)

    @mcp.tool
    async def update_chunk_text(doc_id: str, chunk_id: str, corrected_text: str) -> dict:
        """잘못 파싱된 텍스트/수치를 고치고 그 청크만 즉시 재임베딩해 Qdrant 에 Upsert 한다."""
        return await get_service().update_chunk_text(doc_id, chunk_id, corrected_text)

    @mcp.tool
    async def quarantine_or_delete_document(doc_id: str,
                                            action: Literal["quarantine", "restore", "delete_permanent"]) -> dict:
        """quarantine: AI 검색(search_knowledge)에서 즉시 제외 / restore: 되살리기 /
        delete_permanent: Qdrant 벡터 + rag_catalog + ingest_manifest.json 기록을 영구 삭제."""
        return await get_service().quarantine_or_delete_document(doc_id, action)

    @mcp.tool
    def set_document_category(doc_id: str, category: str) -> dict:
        """문서 카테고리 수동 지정: test_report | paper | patent | datasheet | ppt | meeting | spec | other."""
        return get_service().set_document_category(doc_id, category)

    return mcp


mcp = build_server()

__all__ = ["RagAdminService", "RAG_CATEGORIES", "RAG_TIERS", "mcp"]


if __name__ == "__main__":
    from mcp_servers.http_runner import serve

    serve(mcp, default_port=8007)
