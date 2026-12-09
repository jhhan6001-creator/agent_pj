import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.blackboard import Blackboard  # noqa: E402
from core.config import Settings  # noqa: E402
from core.engine import Engine  # noqa: E402
from core.llm_clients import MockLLMClient  # noqa: E402


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(mock_llm=True, data_dir=tmp_path / "data", workspace_dir=tmp_path / "workspace",
                    mcp_transport="inprocess")


@pytest.fixture
def blackboard(settings: Settings) -> Blackboard:
    settings.ensure_dirs()
    bb = Blackboard(settings.db_path, settings.workspace_dir)
    yield bb
    bb.close()


def make_engine(settings: Settings, reject_first: int = 0) -> Engine:
    return Engine(settings, llm=MockLLMClient(reject_first=reject_first))


@pytest.fixture(autouse=True)
def _reset_mcp_services():
    """inprocess MCP 서버 모듈의 전역 서비스를 테스트마다 초기화."""
    yield
    from mcp_servers import (artifact_curator_server, blackboard_server, compute_excel_server, lab_data_server,
                             meeting_milestone_server, ppt_builder_server, rag_admin_server, rag_server,
                             web_search_server)

    if rag_server._service is not None:
        rag_server._service.close()
    rag_server.set_service(None)
    ppt_builder_server.set_service(None)
    web_search_server.set_service(None)
    compute_excel_server.set_service(None)
    blackboard_server.set_service(None)
    for mod in (artifact_curator_server, rag_admin_server, meeting_milestone_server, lab_data_server):
        mod.set_service(None)
