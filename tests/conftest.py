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
    return Settings(mock_llm=True, data_dir=tmp_path / "data", workspace_dir=tmp_path / "workspace")


@pytest.fixture
def blackboard(settings: Settings) -> Blackboard:
    settings.ensure_dirs()
    bb = Blackboard(settings.db_path, settings.workspace_dir)
    yield bb
    bb.close()


def make_engine(settings: Settings, reject_first: int = 0) -> Engine:
    return Engine(settings, llm=MockLLMClient(reject_first=reject_first))
