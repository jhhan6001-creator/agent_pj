"""Platform 4.30.0: 「광점 하나」 디자인 규칙 (ADR 050). 화면 코드의 순수 함수는 node 로 직접 돌리고, 자료는 모두 합성이다."""
from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from core.api_server import create_app
from core.schemas import Actor, Artifact, SummaryCard

from .conftest import make_engine

ROOT = Path(__file__).resolve().parents[1]
DASH = ROOT / "dashboard"
SRC = DASH / "src"
LEAD, KIM = "lead@example.com", "kim@example.com"


def read(rel: str) -> str:
    return (SRC / rel).read_text(encoding="utf-8")


def _headers(email: str) -> dict[str, str]:
    return {"Cf-Ray": "8abc-ICN", "Cf-Connecting-Ip": "203.0.113.7", "Cf-Access-Authenticated-User-Email": email}


@pytest.fixture
def client(settings):
    settings.lead_emails, settings.require_cf_access = (LEAD,), True
    engine = make_engine(settings)
    engine.ops.upsert_user(LEAD, display_name="한지호", role="lead", discipline="lead", slack_user_id="ULEAD")
    engine.ops.upsert_user(KIM, display_name="김연구", role="member", discipline="hw", slack_user_id="UKIM")
    with TestClient(create_app(engine)) as c:
        c.engine = engine
        yield c


# ================================================================ 1. 서버 답과 화면이 서로 맞는다
def test_required_fields_are_really_in_the_answers(client):
    """화면은 꼭 있어야 할 칸이 빠진 답을 실패로 넘긴다(api/client.ts 의 load). 그 칸을 서버가 늘 보내는지 진짜 서버로 확인한다."""
    head = _headers(LEAD)
    client.engine.settings.refine_loop = "on"  # 다듬은 이력은 켜져 있을 때만 답한다
    pid = client.post("/api/ideas", headers=head, json={"name": "두피 진단기"}).json()["project_id"]
    client.engine.bb.save_artifact(Artifact(
        artifact_id="art_syn", project_id=pid, artifact_type="hw", status="verified", content_path="x.md",
        author=Actor(id="hw_eng", name="HW Eng", role="ai_agent", is_human=False), author_model="mock:m",
        summary=SummaryCard(headline="합성 회로", key_findings=["합성"])))
    member = client.engine.ops.team_pulse()["members"][0]["key"]
    calls = re.findall(r'\bload<.*?>\(\s*(`[^`]*`|"[^"]*")((?:,\s*"\w+")*)', read("api/client.ts"))
    assert len(calls) >= 55
    skipped = []
    for url, need in calls:
        path = re.sub(r"\$\{testQ\(\)\}", "include_test=true", url.strip('`"')).replace("${enc(projectId)}", pid)
        path = path.replace("${enc(project)}", pid).replace("${enc(artifact)}", "art_syn").replace("${enc(artifactId)}", "art_syn")
        path = path.replace("/members/${enc(key)}", f"/members/{member}").replace("${year}", "2026")
        path = path.replace("?${p}", "").replace("?${p.toString()}", "").replace("${days}", "7").replace("${hours}", "24").replace("${limit}", "20")
        path = re.sub(r"\$\{(sync|includeDone|probe [^}]*)\}", "false", path)
        path = re.sub(r"=\$\{[^}]*\}", "=", path)  # 거르기 값은 비운다
        if "${" in path:
            skipped.append(path)
            continue
        res = client.get(path.replace("status=&", "").replace("status=", "status=open") if "bottlenecks" in path else path, headers=head)
        assert res.status_code == 200, f"{path} {res.status_code} {res.text[:200]}"
        answer, keys = res.json(), re.findall(r"\w+", need)
        if keys:
            missing = [k for k in keys if answer.get(k) is None]
            assert not missing, f"{path}: {missing}"
        else:
            assert isinstance(answer, list), path
    # 문서 조각 · 설계함 한 쌍 · 확정한 계획 판본: 자료를 만들어야 부를 수 있다(각 기능 시험이 본다)
    assert len(skipped) == 3, skipped
