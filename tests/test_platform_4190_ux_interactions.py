"""Platform 4.19.0 · 업무 흐름을 끊지 않는 화면 (docs/PLAN_AX_UI_UX_INTERACTIONS_2026-12-21.md, ADR 043)

브라우저 조작은 dashboard/scripts/shots/interactions.mjs 가 본다. 여기서는 순수 함수와 되돌아가면 안 되는 약속만 확인한다.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "dashboard" / "src"


def read(p: str) -> str:
    return (SRC / p).read_text(encoding="utf-8")


def _node_ok() -> bool:
    node = shutil.which("node")
    if not node:
        return False
    v = subprocess.run([node, "--version"], capture_output=True, text=True).stdout.strip().lstrip("v").split(".")
    return tuple(int(x) for x in v[:2]) >= (22, 6)


@pytest.mark.skipif(not _node_ok(), reason="node 22.6 이상 필요 (--experimental-strip-types)")
def test_desk_rows_merge_and_change_count():
    script = f"""
import {{ deskRows, rowChanges }} from {json.dumps((SRC / 'lib' / 'deskRows.ts').as_uri())};
const f = (id, kind, title, ref = {{}}) => ({{ id, kind, title, project_id: 'P1', ref }});
const d = {{
  focus: [f('stage:1', 'stage', '회로 검토'), f('ask:1', 'collab_ask', '보호 회로 확인', {{ collab_id: 'c1' }}), f('gate:1', 'gate', '승인 대기')],
  focus_total: 3,
  collab_requests: [{{ id: 'c1', project_id: 'P1', title: '보호 회로 확인' }}],
  assistant_brief: {{ items: [{{ key: 'b1', kind: 'stage', project_id: 'P1', title: '회로 검토', highlight: '' }}, {{ key: 'b2', kind: 'news', project_id: 'P1', title: '새 근거 자료', highlight: '' }}] }},
}};
const lead = deskRows(d, true), member = deskRows(d, false);
console.log(JSON.stringify({{ lead: lead.rows.map((r) => r.id), member: member.rows.map((r) => r.id), total: lead.total,
  same: rowChanges(['a', 'b'], ['a', 'b']), order: rowChanges(['a', 'b'], ['b', 'a']), add: rowChanges(['a'], ['a', 'b', 'c']) }}));
"""
    res = subprocess.run(["node", "--experimental-strip-types", "--no-warnings", "--input-type=module", "-e", script],
                         capture_output=True, text=True, cwd=ROOT, timeout=60)
    assert res.returncode == 0, res.stderr
    out = json.loads(res.stdout.strip().splitlines()[-1])
    assert out["lead"] == ["gate:1", "collab:c1", "stage:1", "b2"]  # 승인 권한이 있으면 판단 대기가 맨 앞, 같은 일은 한 번
    assert out["member"][0] == "collab:c1" and out["total"] == 4
    assert (out["same"], out["order"], out["add"]) == (0, 1, 2)


def test_only_typed_text_is_sent():
    """추천 · 칩 · 카드 단추는 채우기만 한다. 누르는 것만으로 모델 호출이 나가지 않는다."""
    bus = read("lib/copilotBus.ts")
    assert 'mode: "fill" | "send" = "fill"' in bus and r":\s*$" not in bus
    sends = [(p.name, line.strip()) for p in SRC.rglob("*.tsx") for line in p.read_text(encoding="utf-8").splitlines()
             if re.search(r'askCopilot\(.*"send"\)', line)]
    assert [n for n, _ in sends] == ["MorningDesk.tsx"], sends
    g = read("components/GlobalCopilot.tsx")
    assert 'fill("측정값 비교")' in g and "if (f.prompt) fill(f.prompt)" in g
    assert "sendRef.current(o.prompt)" in g  # 되묻기 선택지는 AI 질문에 대한 답이라 보낸다


def test_conversations_split_by_project_and_account():
    h = read("hooks/useConversations.ts")
    assert "if (runs.current.has(s)) return null" in h  # 연타해도 하나
    assert "who.current !== account" in h and "sessions.current.clear()" in h
    assert "localStorage" not in h and "sessionStorage" not in h  # 대화 원문을 브라우저에 남기지 않는다
    g = read("components/GlobalCopilot.tsx")
    assert "session_id: chat.sessions.current.get(at)" in g and "project_id: at || undefined" in g
    assert "else if (seenScope.current === at)" in g  # 보고 있지 않은 대화의 화면 이동은 실행하지 않는다


def test_unfinished_answer_is_not_shown_as_done():
    g = read("components/GlobalCopilot.tsx")
    assert 'finish("failed", "완료 신호 없이 연결이 끝났습니다.")' in g and "답변 미완료" in g and "응답 수신 중지" in g
    assert "err instanceof ApiError && (err.status === 404 || err.status === 405)" in g  # 연결 실패를 저절로 다시 보내지 않는다


def test_view_state_keeps_no_text():
    v = read("lib/viewState.ts")
    assert "sessionStorage" in v and "localStorage" not in v


def test_model_viewer_views_and_retry():
    m = read("components/Model3DViewer.tsx")
    for label in ("앞", "옆", "전체", "초기화", "다시 열기"):
        assert f'"{label}"' in m or f">{label}<" in m
    assert "autoRotate" not in m
