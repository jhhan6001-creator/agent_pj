"""밝은 테마 재설계 PR-6 (Platform 4.15.0): 화면 2차(달력 · 긴급업무 · 리서치 · 아이디어방 · 내 AI · 설정 · 관리 · 흐름도 · 라이브 오피스).

계획안 13.2 `test_light_pr6_screens2.py` ① ~ ⑥ + 10장 화면별 단정. 파일만 읽는 정적 검사다.
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "dashboard" / "src"


def read(rel: str) -> str:
    return (SRC / rel).read_text(encoding="utf-8")


# ① 달력 빗금 예외: 감싸개 속성 + 빗금 규칙 앞 사유 주석
def test_calendar_stripes_exception():
    # 4.30.0 (ADR 050): 병목 빗금을 걷었다. 「색만으로 말하지 않는다」는 규칙은 그대로이고, 무늬 대신 모양(▲ ■)과 글자(「7일째」)가 맡는다.
    #  빗금이 사라졌으므로 빗금 예외 표시도 화면에서 함께 없어야 한다
    page = read("pages/ScheduleCalendarPage.tsx")
    assert "repeating-stripes-gradient" not in page
    css = read("index.css")
    note = "/* taste roster 「conflicts by texture and text」: 병목은 색이 아니라 모양(▲ ■)과 글자(7일째)로"
    assert note in css
    assert css.index(note) < css.index(".fc .ev-bottleneck {")
    # 10.4: 왼쪽 3px 띠 · 오늘 번짐 막대 · 등장 애니메이션(M-12) 없음, 오늘 날짜는 accent-solid 원
    fc = css[css.index("4.15.0 10.4 FullCalendar"):]
    fc = fc[: fc.index("/* 1.0.3")]
    assert "border-left-width: 3px" not in fc and "repeating-linear-gradient" not in fc
    assert ".fc-daygrid-day-frame::before" not in fc
    assert "rise 320ms" not in fc and ".fc .fc-event:hover" not in fc
    assert "background: rgb(var(--c-accent-solid)); color: rgb(var(--c-fg-on-accent))" in fc
    for hexv in ("#F1F5F9", "#FDE68A", "#F8C9C5", "#475569"):
        assert hexv not in fc, hexv
    # 층 토글 칩은 aria-pressed, 겹침은 화면에서 계산
    assert "aria-pressed={on}" in page and '"ev-overlap"' in page and "겹침:" in page


# ② 라이브 오피스 팔레트 두 벌
def test_office_palette_two_sets():
    pal = read("components/office/palette.ts")
    assert "export const OFFICE_PALETTE" in pal
    assert re.search(r"OFFICE_PALETTE[^=]*=\s*\{\s*light:", pal) or ("light:" in pal and "dark:" in pal)
    assert "export function useOfficePalette" in pal
    office = read("components/LiveOffice.tsx")
    assert "useOfficePalette()" in office
    assert not re.search(r'"#[0-9A-Fa-f]{6}"', office), "LiveOffice 안에 hex 가 남음"


# ③ 오피스 캐릭터 단추 24px 이상(axe target-size)
def test_office_hit_target_24():
    css = read("index.css")
    rule = re.search(r"\.office-hit\s*\{[^}]*\}", css).group(0)
    assert "min-width: 24px" in rule and "min-height: 24px" in rule


# ④ 관리자 콘솔: 4.53.0 부터 왼쪽 목록(SubNav) 한 겹 → 분할 선택(세 겹 SegTabs 없음). 대기함은 목록의 첫 구역
def test_admin_console_three_levels():
    page = read("pages/PipelineImprovePage.tsx")
    assert "<PageTabs" not in page and "inbox={seen ? { count: waiting, view: inboxView } : undefined}" in page
    assert "반영 후 되돌릴 수 없음" in page
    # KPI 는 대기함 구역에서만(대기함 화면 안에 있다)
    assert page.index("const inboxView") < page.index("{kpis && (") < page.index("<AdminConsole")
    console = read("pages/AdminConsole.tsx")
    assert "<SubNav" in console and 'label="지식·기준 관리 구역"' in console and "<SegTabs" not in console
    assert "(팀장 전용)" not in console and "locked: true" in console
    sub = read("components/SubNav.tsx")
    assert "<IconLock" in sub and "팀장 전용" in sub  # 4.30.0: AX 아이콘
    mon = read("components/AdminMonitor.tsx")
    assert "<SegTabs" in mon  # 관제 보기 · 기간은 분할 선택 유지
    assert "<ChartTable" in mon and "마지막 갱신" in read("components/AdminMonitor.tsx")
    assert "connectNulls={false}" in mon  # 값 없는 날은 선을 끊는다


# ⑤ 비용 패널은 차트 변수 + 표로 보기 + 합계 행
def test_cost_panel_chart_vars():
    cost = read("components/CostPanel.tsx")
    assert "var(--chart-" in cost
    assert "<ChartTable" in cost and "<tfoot>" in cost and "font-mono" not in cost
    assert 'export function ChartTable' in read("components/ChartTable.tsx")


# ⑥ T-21 흐름도 고른 단계 연결선
def test_t21_flow_selected_edge():
    # 4.30.0(ADR 050): 캔버스 대신 빛길. 고른 단계의 이웃한 길만 진해지고 나머지는 물러난다
    flow, stage, css = read("pages/LivePipeline.tsx"), read("components/run/RunStage.tsx"), read("styles/instruments.css")
    assert 'className="flow-near" data-lit={p.lit || undefined}' in stage and ".flow-near[data-lit] { stroke: var(--chart-team); }" in css
    assert ".flow-stage[data-look] .flow-lines > path:not(.flow-near) { opacity: 0.4; }" in css
    assert "<Background" not in flow and "ReactFlow" not in flow
    # 10.11: 멈춘 까닭 옆의 재시도 · 휴대폰은 목록 안에서 펼치고 「다음 단계」로 넘어간다
    assert "이 단계부터 재시도" in flow and "다음 단계" in flow


# 10.5 긴급 · 단기업무
def test_urgent_one_header_and_groups():
    panel = read("components/UrgentTaskPanel.tsx")
    assert "단기 · 긴급 분배 보드" not in panel
    groups = read("lib/urgent.ts")  # 4.30.0(ADR 050): 기한 순서로 묶는 셈은 화면 밖 순수 함수로 옮겼다
    for g in ('"지난 기한"', '"이번 주"', '"기한 없음"'):
        assert g in groups, g
    assert "bands(" in panel and 'from "../lib/urgent"' in panel
    for hexv in ("#0A0D12", "#080A0E", "#0B0D12", "#1B1014", "#101218"):
        assert hexv not in panel
    assert "opacity-75" not in panel and "transition-all" not in panel
    assert "<Meter" in panel and "진행 중인 #긴급업무가 없습니다" in panel
    page = read("pages/UrgentTasksPage.tsx")
    assert "<PageHeader" not in page and "<UrgentTaskPanel" in page


# 10.6 리서치
def test_research_tabs_and_grade_counts():
    page = read("pages/ResearchDbPage.tsx")
    assert "<PageTabs" in page and "<Kpi" not in page
    # 4.30.0(ADR 050): 등급 셈과 거르기는 근거 눈금(EvidenceBench)이 함께 한다
    assert "<EvidenceBench" in page and 'aria-label="근거 등급"' in read("components/EvidenceBench.tsx") and "sticky top-0" in page
    ws = read("components/Workspace.tsx")
    assert '"opacity-60"' not in ws and "출처 미확인" in ws


# 10.7 아이디어방
def test_idea_room_stepper_and_light():
    idea = read("components/IdeaRoomPanel.tsx")
    assert "bg-ink-900" not in idea and "bg-overlay/[0.08]" not in idea
    # 4.30.0(ADR 050): 진행 단계는 과제 계기판과 같은 레일(CourseView)이 그린다
    assert "<CourseView" in idea and 'aria-current={i === at ? "step" : undefined}' in read("components/CourseView.tsx")
    assert "light-edge" in idea and 'data-source="personal"' in idea
    assert "glass-thin" in idea and "새 의견 {unread.length}개 보기" in idea
    assert 'label="아이디어방 보기"' in idea and "<SegTabs" in idea


# 10.8 내 AI 연결
def test_my_ai_connection_layers():
    page = read("pages/MyAiConnectionPage.tsx")
    assert "<PageTabs" in page and "<SubNav" in page
    assert "shadow-[inset_0_-2px_0_#01B2BA]" not in page
    # 4.30.0: 지금 실행 경로 한 문장은 휴대폰 시트와 함께 쓰려고 ConnectRoute.tsx 로 옮겼다
    route = read("components/ConnectRoute.tsx")
    assert "AX 작업은 지금" in route and "다음: " in route and "<RouteNow" in page and "<RouteNow" in read("components/AiQuickSheet.tsx")
    # 4.30.0: 만료는 위쪽 띠 대신 그 구독의 줄에서 알린다(호박 ▲ + 다시 로그인 필요, 줄이 스스로 펼쳐진다)
    assert 'if (p.status === "expired") return ["warn", "다시 로그인 필요"];' in page
    assert 'const open = h.live || (want ?? p.status === "expired");' in page and "다시 연결" in page
    assert "이 PC에서 AX 작업이 멈춥니다" in page
    assert "mono mr-2 inline-flex h-6 w-6" not in page  # 단계 번호 원은 모노 테두리 원이 아님


# 10.9 내 설정 · 회사 메일
def test_settings_subnav_and_mail_steps():
    page = read("pages/MySettingsPage.tsx")
    assert "<SubNav" in page and 'aria-label="메일 준비 순서"' not in page
    mail = read("components/MailPersonalSettings.tsx")
    assert 'title="회사 메일"' in mail and "rounded-xl border border-line bg-surface/70" not in mail
    # 예시 문구는 합성 값
    assert "easytem" not in mail and "company.example" in mail


# 10.2 · 10.3 PR-5에서 넘긴 것
def test_deferred_from_pr5():
    pulse = read("components/TeamPulseMatrix.tsx")
    assert "<table" in pulse and "sticky left-0" in pulse and "기록 없음" in pulse
    lib = read("pages/ArtifactLibrary.tsx")
    assert "(선택됨)" in lib and "bg-accent-softer" in lib and "opacity-50" not in lib
    plan = read("components/PlanReviewBoard.tsx")
    assert "function AiReviseCompare" in plan and "원래대로" in plan


# 10.14 로그인 카드
def test_login_card_studio():
    # 4.30.0 (ADR 050): 카드 그림은 AccountGate 가 맡고, AuthContext 는 계정 상태만 판정한다
    gate, auth = read("components/AccountGate.tsx"), read("context/AuthContext.tsx")
    assert "auth-card light-studio" in gate and "<AccountGate" in auth
    light = read("styles/light.css")
    assert re.search(r'\.auth-bg \{[^}]*background-image: none', light)
