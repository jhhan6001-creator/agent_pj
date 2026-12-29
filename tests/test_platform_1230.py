"""Platform 1.23.0 · 대시보드 UI/UX 개선 지시서(RD-AX_UIUX_Refinement_Agent) 완료 조건 검사.

- P0-1 공통 토큰: 12·13px 글자 토큰(meta · aux), 고정 9~11px 제거, 모션 단계 토큰
- P0-2 카드 광원: 정보 카드는 정적 하이라이트만, 조작 카드만 추적 광원 · 반복 입력 무시 · disabled
- P0-2 모달: 연 요소로 포커스 복귀(useDialogFocus)
- P1-4 AI 작업 출처: PC 이름 비노출, 진행 효과 1개, 대기 중 정지
- P1-5 라이브 오피스: 상태 기반 구역 조명 · SVG id 범위 · 실제 통과(passed)에서만 완료 물결
- P1-6 발전 과정: 서버 시각만 사용 · 「요청에 보냄」 · 재조회 중복 없음 · 초안 줄 비교
- P2-7 측정값: 빈 값 「미측정」(0과 구분) · 같은 단위일 때만 변화량 · 병목 경과 일수 · 진행 막대 통일 · 사진 확대
순수 함수는 node(--experimental-strip-types)로 직접 실행한다. node 22.6 미만이면 그 검사만 건너뛴다.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DASH = ROOT / "dashboard"
SRC = DASH / "src"


def read(rel: str) -> str:
    return (SRC / rel).read_text(encoding="utf-8")


def _node_ok() -> bool:
    node = shutil.which("node")
    if not node:
        return False
    out = subprocess.run([node, "--version"], capture_output=True, text=True).stdout.strip().lstrip("v")
    try:
        major, minor = (int(x) for x in out.split(".")[:2])
    except ValueError:
        return False
    return (major, minor) >= (22, 6)


def run_ts(script: str) -> dict:
    """lib/*.ts 를 불러 JSON 한 줄을 출력하는 ES 모듈을 실행한다."""
    res = subprocess.run(["node", "--experimental-strip-types", "--no-warnings", "--input-type=module", "-e", script],
                         capture_output=True, text=True, cwd=str(ROOT), timeout=60)
    assert res.returncode == 0, res.stderr
    return json.loads(res.stdout.strip().splitlines()[-1])


needs_node = pytest.mark.skipif(not _node_ok(), reason="node 22.6 이상 필요")


def test_versions_synced_1230():
    v = tomllib.loads((ROOT / "core" / "versions.toml").read_text(encoding="utf-8"))
    pkg = json.loads((DASH / "package.json").read_text(encoding="utf-8"))
    # 1.24.0 부터는 test_platform_1240 이 정확한 번호를 본다. 여기서는 버전 파일끼리 맞는지만 확인한다
    assert v["platform"] == pkg["version"]
    assert tuple(int(x) for x in v["platform"].split(".")) >= (1, 23, 0)
    assert tuple(int(x) for x in v["engine"].split(".")) >= (2, 11, 0) and tuple(int(x) for x in v["connect"].split(".")) >= (0, 10, 4)  # 2.12.0 부터 즉답 경로 추가, 3.5.0 에서 Connect 0.10.5


def test_type_and_motion_tokens():
    tw = (DASH / "tailwind.config.js").read_text(encoding="utf-8")
    assert 'meta: ["0.8rem"' in tw and 'aux: ["0.8667rem"' in tw  # 12px · 13px (rem → 큰 글씨 모드 비례)
    # 4.16.0 T-25: 옛 이름(brand-bright · seg · st · brand 객체의 ink 키)은 없다
    assert 'ink: v("accent")' not in tw and "brand-bright" not in tw and "seg: {" not in tw and "st: {" not in tw
    # 4.13.0 (T-09 · T-10, MOTION_PLANS M-05)
    for k in ('press: "160ms"', 'hover: "150ms"', 'tab: "200ms"', 'menu: "180ms"', 'panel: "260ms"', 'modal: "250ms"', 'sheet: "500ms"', 'toast: "400ms"'):
        assert k in tw
    tokens = read("styles/design-tokens.css")
    for k in ("--dur-press: 160ms", "--dur-hover: 150ms", "--dur-tab: 200ms", "--dur-menu-in: 180ms", "--dur-panel-in: 260ms",
              "--dur-modal-in: 250ms", "--dur-sheet: 500ms"):
        assert k in tokens
    css = read("index.css")
    assert '.modal[data-state="open"] { transition-duration: var(--dur-modal-in); }' in css and ".modal-in" not in css  # 4.13.0 M-06 (T-11)
    assert ".seg-indicator" in css and "clip-path var(--dur-tab)" in css  # 4.13.0 M-02 (T-12)


def test_no_fixed_tiny_korean_text():
    bad = []
    for p in SRC.rglob("*.tsx"):
        s = p.read_text(encoding="utf-8")
        if re.search(r"text-\[(9|10|11)px\]", s):
            bad.append(p.name)
    assert not bad, bad
    # 지시서가 짚은 다섯 파일은 브랜드 청록을 토큰으로
    for f in ("MobileStatusHome", "UrgentTaskPanel", "GlobalCopilot", "MailDraftModal", "IdeaRoomPanel"):  # 3.0.0: 비서 → 코파일럿
        s = read(f"components/{f}.tsx")
        assert "[#01B2BA]" not in s and "text-[#7CEAEF]" not in s and "bg-[#101218]" not in s, f


def test_spotlight_card_split_info_and_action():
    s = read("components/fx/SpotlightCard.tsx")
    assert "disabled?: boolean" in s and "aria-disabled" in s
    assert "if (e.repeat) return;" in s and "onKeyUp" in s  # 반복 입력 무시 · Space는 뗄 때 1회
    assert "requestAnimationFrame" in s  # 추적은 프레임당 1회
    assert "onMouseMove={interactive ? handleMove : undefined}" in s  # 정보 카드는 추적 없음
    assert 'data-card={interactive ? "action" : "info"}' in s
    assert "motion-reduce:hidden" in s and "hover:-translate-y" not in s  # 4.13.0 M-01 (T-16)


def test_dialogs_return_focus():
    hook = read("hooks/useDialogFocus.ts")
    assert "opener.focus({ preventScroll: true })" in hook and "[data-autofocus]" in hook and 'e.key !== "Tab"' in hook
    # 4.30.0 (ADR 050): 입력 창은 SheetDialog 한 틀을 쓴다. 초점 규칙은 그 틀(PC)과 MobileBottomSheet(휴대폰)가 맡고, 창마다 따로 만들지 않는다
    frame, phone = read("components/SheetDialog.tsx"), read("components/MobileBottomSheet.tsx")
    assert "useDialogFocus(box" in frame and "ref={box}" in frame and 'role="dialog"' in frame and 'aria-modal="true"' in frame
    assert "onOpenAutoFocus" in phone and "onCloseAutoFocus" in phone
    for rel in ("components/MailDraftModal.tsx", "components/PromoteModal.tsx", "components/BottleneckModal.tsx",
                "components/CharacterCustomizer.tsx", "components/ExternalWorkBar.tsx", "components/NewProjectKickoffModal.tsx",
                "components/PlanPreviewDialog.tsx", "components/ThumbDialog.tsx", "components/NewItemModal.tsx", "pages/StatusHome.tsx"):
        s = read(rel)
        assert "<SheetDialog" in s and "useSheet(" in s, rel
    # 일정 등록 창은 달력과 첫 화면이 같은 것을 쓴다
    assert "<NewItemModal" in read("pages/ScheduleCalendarPage.tsx") and "<NewItemModal" in read("components/ActionRadarWidget.tsx")
    # 화면을 거의 다 쓰는 도구와 코파일럿은 자기 자리를 갖되 같은 초점 규칙을 쓴다
    for rel in ("components/GlobalCopilot.tsx", "components/PhotoLightbox.tsx", "components/RevisionReview.tsx"):
        s = read(rel)
        assert "useDialogFocus(" in s and any(r in s for r in ("ref={dialogRef}", "ref={ref}", "ref={box}")), rel


def test_ai_working_source_without_pc_name():
    w = read("components/AiWorking.tsx")
    assert "mine.pc" not in w and "그분 PC" not in w
    assert "export function sourceLabel" in w and "ProviderMark" in w
    assert 'style={{ color: personal ? PERSONAL_INK : ENGINE_INK }}' in w  # 출처 색은 상태와 분리(4.12.3 글자용 _INK, T-07)
    assert "ai-shimmer" not in w
    sig = read("components/AiSignals.tsx")
    body = sig[sig.index("export function personalLine"):sig.index("export function ProjectAiMark")]
    assert "a.pc" not in body
    css = read("index.css")
    assert "ai-dot" not in css and ".led {" in css  # 4.13.0 M-08 (T-17)
    assert "ai-bar" not in css and '.light-sweep[data-state="wait"]::after' in css  # 4.13.0 M-10 (T-18)


def test_live_office_lighting():
    s = read("components/LiveOffice.tsx")
    room = read("components/office/SvgRoom.tsx")  # 4.61.0: 선으로 그린 방과 조명은 방 그림을 못 받았을 때 쓴다
    assert "export function zoneLights" in room and "<SvgLights" in read("components/office/OfficeRoom.tsx")
    assert "Math.min(0.2," in room  # 밝기 상한
    assert 'live[a.id].status === "passed"' in s  # 실제 통과에서만 기뻐한다
    assert "useId()" in s and "uid={`${scope}-${meta.id}`}" in s and "scope={scope}" in s
    ch = read("components/office/Character.tsx")
    assert "radialGradient id={`sh-${uid}`}" in ch
    assert ".office-done" not in read("index.css")  # 완료 물결은 축하 이펙트 하나로 합쳤다(4.60.0)


def test_idea_timeline_component_wired():
    s = read("components/IdeaRoomPanel.tsx")
    assert "<IdeaTimeline key={projectId}" in s and "의견 ${e.noteCount}개를 요청에 보냄" in s
    assert "반영됨" not in s
    assert "<PhotoLightbox" in s and "e.preventDefault(); setShot(i);" in s


@needs_node
def test_idea_timeline_pure():
    out = run_ts("""
import { buildIdeaTimeline } from './dashboard/src/lib/ideaTimeline.ts';
const room = { notes: [
  { id: 1, author_name: '연구원A', body: '첫 의견\\n세부', files: [{ kind: 'image', name: 'a.jpg' }], digest: '정리', provider: 'codex', status: 'done',
    created_at: '2026-12-01T01:00:00Z', digested_at: '2026-12-01T01:05:00Z' },
  { id: 2, author_name: '연구원B', body: '두 번째 의견', files: [], digest: '', provider: '', status: 'waiting', created_at: '2026-12-01T02:00:00Z', digested_at: '' } ],
  drafts: [
  { id: 11, version: 2, author_name: '연구원A', feedback: '발열 반영', note_ids: [1, 2], status: 'done', content_md: 'a\\nb\\nc', error: '', provider: 'codex',
    created_at: '2026-12-01T04:00:00Z', finished_at: '2026-12-01T04:10:00Z' },
  { id: 10, version: 1, author_name: '연구원A', feedback: '', note_ids: [1], status: 'done', content_md: 'a\\nb', error: '', provider: 'codex',
    created_at: '2026-12-01T03:00:00Z', finished_at: '2026-12-01T03:10:00Z' } ] };
const a = buildIdeaTimeline(room), b = buildIdeaTimeline(JSON.parse(JSON.stringify(room)));
console.log(JSON.stringify({ kinds: a.map(e => e.kind), keys: a.map(e => e.key), again: b.map(e => e.key),
  photos: a[0].photos, authors: [...new Set(a.filter(e => e.kind === 'note').map(e => e.who))].length,
  req: a.find(e => e.key === 'request-11').noteCount, diff: a.find(e => e.key === 'draft-11').diff, first: a.find(e => e.key === 'draft-10').diff ?? null,
  empty: buildIdeaTimeline(null).length }));
""")
    assert out["kinds"] == ["note", "digest", "note", "request", "draft", "request", "draft"]
    assert out["keys"] == out["again"] and len(set(out["keys"])) == len(out["keys"])  # 재조회 시 중복 없음
    assert out["photos"] == 1 and out["authors"] == 2 and out["req"] == 2
    assert out["diff"] == {"base": 1, "added": 1, "removed": 0} and out["first"] is None  # 이전 판이 있을 때만 비교
    assert out["empty"] == 0


@needs_node
def test_measure_pure():
    out = run_ts("""
import { quantText, quantDelta, parseQuant, bottleneckSpan } from './dashboard/src/lib/measure.ts';
console.log(JSON.stringify({
  empty: quantText(''), zero: quantText('0'), keep: quantText('45.0 °C'),
  up: quantDelta('45 °C', '47.5 °C'), down: quantDelta('12%', '10%'), unit: quantDelta('50 mΩ', '50 Ω'), range: quantDelta('40-45 °C', '46 °C'),
  missing: quantDelta('', '3'), same: quantDelta('1.20 mm', '1.2 mm'), comma: parseQuant('1,200 ppm').value,
  open: bottleneckSpan({ start: '2026-12-01', end: '2026-12-20', open: true }, '2026-12-16'),
  closed: bottleneckSpan({ start: '2026-12-01', end: '2026-12-05', open: false }, '2026-12-16') }));
""")
    assert out["empty"] == "미측정" and out["zero"] == "0" and out["keep"] == "45.0 °C"
    assert out["up"] == "+2.5 °C" and out["down"] == "−2%"
    assert out["unit"] is None and out["range"] is None and out["missing"] is None
    assert out["same"] == "변화 없음" and out["comma"] == 1200
    assert out["open"] == "보고 후 15일 경과" and out["closed"] == "5일간"


def test_progress_and_evidence_views():
    ws = read("components/Workspace.tsx")
    assert 'quantitative_data || "-"' not in ws and "UNMEASURED" in ws and "quantDelta(r.prev_quant, r.new_quant)" in ws
    pw = read("pages/ProjectWorkspace.tsx")
    assert "<SegmentedTrackBar fluid pct={pct}" in pw and "to-[#38BDF8]" not in pw
    gantt = read("components/AnnualGanttView.tsx")
    assert "bottleneckSpan(b, plan.today)" in gantt
