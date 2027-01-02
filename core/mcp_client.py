"""로컬 MCP 서버 호출 및 도구 바인딩 래퍼 (명세서 v0.2 1장).

- auto (기본, v0.4): 127.0.0.1:800x 의 HTTP MCP 서버가 켜져 있으면 HTTP, 아니면 stdio
- http        : scripts/start_mcp_servers.py 로 띄운 Streamable HTTP 서버에 X-Lead-Token 헤더로 접속
                (팀장 Antigravity App 과 같은 서버를 함께 써서 Qdrant 파일 잠금 충돌이 없다)
- stdio       : mcp_servers/*.py 를 현재 파이썬으로 하위 프로세스 실행 (keep_alive 로 재사용)
- inprocess   : 같은 프로세스에서 FastMCP 서버 객체에 메모리로 연결 (MCP_TRANSPORT=inprocess)

에이전트/엔진은 이 클래스의 도구 바인딩 메서드만 쓴다.
- rag    : ingest_document / search_knowledge
- ppt    : build_presentation / update_presentation_slides / refresh_presentation_figures (코어 PR 4)
- web    : search_web_market / search_pubmed_papers / search_patents          (v0.3)
           search_papers / search_fda_devices                                  (Engine 4.27.0)
- compute: run_engineering_calc / generate_wbs_excel                          (v0.3)
"""
from __future__ import annotations

import inspect
import json
import logging
import os
import socket
import sys
from typing import Any, Optional

from . import change_log
from .config import PROJECT_ROOT, Settings

log = logging.getLogger("rdax.mcp")

SERVERS = {
    "rag": "rag_server",
    "ppt": "ppt_builder_server",
    "web": "web_search_server",
    "compute": "compute_excel_server",
    "blackboard": "blackboard_server",
    # v0.6
    "curator": "artifact_curator_server",
    "meeting": "meeting_milestone_server",
    "lab": "lab_data_server",
}
# HTTP 포트 = MCP_BASE_PORT(기본 8001) + 순번  (v0.61 최종: 8001~8008)
#   8001 rag(+RAG 정화 통합) | 8002 ppt | 8003 web | 8004 compute | 8005 blackboard
#   8006 curator | 8007 meeting | 8008 lab
PORT_OFFSETS = {"rag": 0, "ppt": 1, "web": 2, "compute": 3, "blackboard": 4,
                "curator": 5, "meeting": 6, "lab": 7}
ANTIGRAVITY_NAMES = {"rag": "rd_rag", "ppt": "rd_ppt", "web": "rd_research", "compute": "rd_compute",
                     "blackboard": "rd_blackboard", "curator": "rd_artifact_curator",
                     "meeting": "rd_meeting_milestone", "lab": "rd_lab_data"}
# v0.61 에서 없앤 Antigravity 서버 이름 (전역 설정에 남아 있으면 지운다)
RETIRED_ANTIGRAVITY_NAMES = ("rd_rag_admin",)


def server_port(settings: Settings, server: str) -> int:
    return settings.mcp_base_port + PORT_OFFSETS[server]


def server_url(settings: Settings, server: str) -> str:
    return f"http://{settings.mcp_host}:{server_port(settings, server)}/mcp"


def port_open(host: str, port: int, timeout: float = 0.3) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False
# 문서 파싱·PPT 렌더링은 오래 걸릴 수 있다
TOOL_TIMEOUT_S = {"ingest_document": 1800, "build_presentation": 900, "update_presentation_slides": 900,
                  "refresh_presentation_figures": 900, "search_knowledge": 120,
                  "search_web_market": 90, "search_patents": 90, "search_pubmed_papers": 90,
                  "search_papers": 90, "search_fda_devices": 90,
                  "run_engineering_calc": 30, "generate_wbs_excel": 120,
                  "generate_test_report_from_csv": 300, "update_chunk_text": 120}


class MCPError(RuntimeError):
    pass


class MCPGateway:
    def __init__(self, settings: Settings, transport: Optional[str] = None, llm: Any = None):
        self.settings = settings
        self.llm = llm  # inprocess 모드에서 서버 서비스에 같은 LLM 클라이언트를 넘김
        self.transport = (transport or settings.mcp_transport or "stdio").lower()
        self._clients: dict[str, Any] = {}
        self.server_transport: dict[str, str] = {}  # 서버별 실제 사용 방식 (대시보드 표시용)

    def _env(self) -> dict[str, str]:
        env = dict(os.environ)  # .env 로 읽은 키까지 하위 프로세스에 전달
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUTF8"] = "1"
        if self.settings.mock_llm:
            env["LLM_MOCK"] = "1"
        # 하위 프로세스도 같은 데이터/작업 폴더를 쓰도록 고정
        env["DATA_DIR"] = str(self.settings.data_dir)
        env["WORKSPACE_DIR"] = str(self.settings.workspace_dir)
        env["QDRANT_PATH"] = str(self.settings.qdrant_path)
        env["PPT_TEMPLATE"] = str(self.settings.template_path)
        return env

    def _client(self, server: str) -> Any:
        if server in self._clients:
            return self._clients[server]
        from fastmcp import Client

        module_name = SERVERS[server]
        mode = self.transport
        if mode == "auto":
            mode = "http" if port_open(self.settings.mcp_host, server_port(self.settings, server)) else "stdio"
            log.info("MCP %s: %s 방식으로 연결", server, mode)
        self.server_transport[server] = mode
        if mode == "http":
            from fastmcp.client.transports import StreamableHttpTransport

            client = Client(StreamableHttpTransport(server_url(self.settings, server),
                                                    headers={"X-Lead-Token": self.settings.lead_mcp_token}))
        elif mode == "inprocess":
            import importlib

            module = importlib.import_module(f"mcp_servers.{module_name}")
            # 같은 프로세스에서는 엔진과 같은 설정/LLM 을 쓰는 서비스를 주입한다
            if hasattr(module, "build_inprocess_service"):  # v0.6 서버
                if module._service is None:
                    module.set_service(module.build_inprocess_service(self.settings, self.llm))
            elif server == "rag":
                module.set_service(module.RagService(self.settings, self.llm))
            elif server == "ppt":
                module.set_service(module.PptBuilderService(self.settings, self.llm))
            elif server == "web":
                module.set_service(module.WebSearchService(self.settings))
            elif server == "blackboard":
                module.set_service(module.BlackboardService(self.settings))
            else:
                module.set_service(module.ComputeExcelService(self.settings))
            client = Client(module.mcp)
        else:
            from fastmcp.client.transports import PythonStdioTransport

            script = PROJECT_ROOT / "mcp_servers" / f"{module_name}.py"
            log_dir = self.settings.data_dir / "logs"
            log_dir.mkdir(parents=True, exist_ok=True)
            transport = PythonStdioTransport(
                script_path=script, env=self._env(), cwd=str(PROJECT_ROOT),
                python_cmd=sys.executable, keep_alive=True,
                log_file=log_dir / f"mcp_{server}.log",  # 서버 로그는 화면 대신 파일로
            )
            client = Client(transport)
        self._clients[server] = client
        return client

    async def call(self, server: str, tool: str, args: dict[str, Any]) -> Any:
        client = self._client(server)
        extra: dict[str, Any] = {}
        if "meta" in inspect.signature(client.call_tool).parameters:  # 4.29.0: 요청한 사람 (옛 fastmcp 에는 없다)
            extra["meta"] = {change_log.META_KEY: change_log.outgoing()}
        try:
            async with client:
                result = await client.call_tool(tool, args, timeout=TOOL_TIMEOUT_S.get(tool, 300), **extra)
        except Exception as exc:  # noqa: BLE001
            raise MCPError(f"{server}.{tool} 호출 실패: {exc}") from exc
        data = getattr(result, "data", None)
        if data is not None:
            return data
        structured = getattr(result, "structured_content", None)
        if structured is not None:
            return structured.get("result", structured)
        texts = [getattr(c, "text", "") for c in getattr(result, "content", [])]
        try:
            return json.loads("".join(texts))
        except json.JSONDecodeError:
            return "".join(texts)

    async def call_list(self, server: str, tool: str, args: dict[str, Any]) -> list[Any]:
        """v0.62: 조회형 도구 호출 → JSON Envelope 에서 items 만 꺼낸다. ok=false 면 MCPError."""
        from .mcp_response import EnvelopeError, unwrap_items

        res = await self.call(server, tool, args)
        try:
            return unwrap_items(res)
        except EnvelopeError as exc:
            raise MCPError(f"{server}.{tool} 조회 실패: {exc}") from exc

    async def close(self) -> None:
        for client in self._clients.values():
            try:
                await client.close()
            except Exception:  # noqa: BLE001
                pass
        self._clients.clear()

    # ------------------------------------------------------------ 도구 바인딩
    async def ingest_document(self, file_path: str, tier: str, project_id: str, domain: str = "general") -> dict[str, Any]:
        return await self.call("rag", "ingest_document",
                               {"file_path": file_path, "tier": tier, "project_id": project_id, "domain": domain})

    async def search_knowledge(self, query: str, project_id: str, tiers: Optional[list[str]] = None,
                               domain: Optional[str] = None, top_k: int = 5,
                               include_test: bool = False) -> list[dict[str, Any]]:
        args: dict[str, Any] = {"query": query, "project_id": project_id, "top_k": top_k}
        if tiers:
            args["tiers"] = tiers
        if domain:
            args["domain"] = domain
        if include_test:
            args["include_test"] = True
        return await self.call_list("rag", "search_knowledge", args)

    async def build_presentation(self, deck_spec_json: str, project_id: str,
                                 output_filename: str = "exec_pitch_v1.pptx",
                                 enable_visual_qa: bool = True, *, visibility: str = "internal",
                                 stage_id: str = "", stage_title: str = "") -> dict[str, Any]:
        args: dict[str, Any] = {"deck_spec_json": deck_spec_json, "project_id": project_id,
                                "output_filename": output_filename, "enable_visual_qa": enable_visual_qa}
        # 코어 PR 4: 기본값이 아닐 때만 넘긴다 (이전 서버와 호환)
        if visibility != "internal":
            args["visibility"] = visibility
        if stage_id:
            args["stage_id"], args["stage_title"] = stage_id, stage_title
        return await self.call("ppt", "build_presentation", args)

    async def update_presentation_slides(self, project_id: str, deck_spec_json: str, slide_nos: list[int],
                                         deck_id: str = "", base_pptx_path: str = "",
                                         enable_visual_qa: bool = True) -> dict[str, Any]:
        """코어 PR 4: 3-Way 부분 정정 (지정 장만 갱신, 수동 편집 장은 보존 + 정정안 삽입)."""
        return await self.call("ppt", "update_presentation_slides", {
            "project_id": project_id, "deck_spec_json": deck_spec_json, "slide_nos": [int(n) for n in slide_nos],
            "deck_id": deck_id, "base_pptx_path": base_pptx_path, "enable_visual_qa": enable_visual_qa,
        })

    async def refresh_presentation_figures(self, project_id: str, deck_id: str = "",
                                           enable_visual_qa: bool = True) -> dict[str, Any]:
        """코어 PR 4: 새 판이 생긴 그림에 묶인 장만 다시 그린다."""
        return await self.call("ppt", "refresh_presentation_figures", {
            "project_id": project_id, "deck_id": deck_id, "enable_visual_qa": enable_visual_qa,
        })

    # ---- v0.3: 외부 리서치
    async def search_web_market(self, query: str, max_results: int = 5) -> list[dict[str, Any]]:
        return await self.call_list("web", "search_web_market", {"query": query, "max_results": max_results})

    async def search_pubmed_papers(self, query: str, max_results: int = 5) -> list[dict[str, Any]]:
        return await self.call_list("web", "search_pubmed_papers", {"query": query, "max_results": max_results})

    async def search_patents(self, query: str, max_results: int = 5) -> list[dict[str, Any]]:
        return await self.call_list("web", "search_patents", {"query": query, "max_results": max_results})

    async def _with_notices(self, tool: str, query: str, max_results: int) -> dict[str, Any]:
        """{"items": [...], "notices": [...]}. 조회에 실패하면 MCPError."""
        from .mcp_response import EnvelopeError, unwrap_items

        res = await self.call("web", tool, {"query": query, "max_results": max_results})
        try:
            return {"items": unwrap_items(res), "notices": list((res or {}).get("notices") or []) if isinstance(res, dict) else []}
        except EnvelopeError as exc:
            raise MCPError(f"web.{tool} 조회 실패: {exc}") from exc

    async def search_papers(self, query: str, max_results: int = 5) -> dict[str, Any]:
        """공학 · 의학 논문 (Crossref · Europe PMC · arXiv, 철회 논문 제외)."""
        return await self._with_notices("search_papers", query, max_results)

    async def search_fda_devices(self, query: str, max_results: int = 8) -> dict[str, Any]:
        """미국 FDA 제품 분류 · 510(k) · 리콜 · 이상사례 신고 건수."""
        return await self._with_notices("search_fda_devices", query, max_results)

    # ---- v0.3: 계산 / WBS 엑셀
    async def run_engineering_calc(self, expression_or_script: str,
                                   variables: Optional[dict[str, float]] = None) -> dict[str, Any]:
        return await self.call("compute", "run_engineering_calc",
                               {"expression_or_script": expression_or_script, "variables": variables or {}})

    async def generate_wbs_excel(self, wbs_json: str, project_id: str, output_filename: str = "proto_wbs_v1.xlsx",
                                 charter_json: str = "") -> dict[str, Any]:
        return await self.call("compute", "generate_wbs_excel", {
            "wbs_json": wbs_json, "project_id": project_id,
            "output_filename": output_filename, "charter_json": charter_json,
        })

    # ---- v0.4: RAG 문서 관리 (대시보드)
    async def list_documents(self, include_test: bool = True) -> list[dict[str, Any]]:
        return await self.call_list("rag", "list_documents", {"include_test": include_test})

    async def delete_document(self, source_file: str, tier: Optional[str] = None,
                              project_id: Optional[str] = None) -> dict[str, Any]:
        args: dict[str, Any] = {"source_file": source_file}
        if tier:
            args["tier"] = tier
        if project_id:
            args["project_id"] = project_id
        return await self.call("rag", "delete_document", args)
