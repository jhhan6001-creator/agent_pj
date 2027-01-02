"""Engine 4.29.0 · Platform 4.88.0 · 화면별 AX 정의의 단일 목록 (RD-AX 5.0 작업 단위 10, ADR 090).

통합설계안 v1.2 7.2(화면별 역할과 첫 제안 명세)와 통합개발기준 2.3(탭 정의 단일 목록)을 한곳에 둔다.
열 수 있는 위치 · 표시 이름 · 먼저 읽을 근거 · 허용 행동 · 결과 복귀 위치 · 고를 수 있는 대상 종류를 한 행에 적는다.

- 과제 화면의 탭 15개는(4.97.0: 「정밀 검사」 추가, 단위 17) dashboard/src/pages/ProjectWorkspace.tsx 의 subs 와 같은 순서다. 화면 쪽 이름표
  (dashboard/src/lib/copilotSurfaces.ts)는 이 목록의 사본이며 시험이 두 목록의 일치를 확인한다.
- 코파일럿의 화면 이동 도구(navigate_to)는 이 목록의 탭만 연다. 권한이 없어 열 수 없는 탭은 도구 후보에서 뺀다.
- 탭 이동 · 같은 항목 재선택은 모델을 부르지 않는다(27.3). 이 목록은 규칙 판단과 근거 묶음에만 쓴다.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Optional


@dataclass(frozen=True)
class Surface:
    id: str                      # 과제 탭 id 또는 화면(route) id
    label: str                   # 화면에 보이는 이름
    reads: tuple[str, ...]       # 가장 먼저 읽을 자료 (7.2)
    first_offer: str             # 선제 제안의 예 (7.2) — 사실이 있을 때만 같은 형식으로 채운다
    runs_at: str                 # 제안이 실행되는 위치 (결과 복귀 위치)
    actions: tuple[str, ...]     # 이 화면에서 코파일럿이 권할 수 있는 행동 (읽기 · 초안 · 확인 버튼)
    perm: str = ""               # 열람에 필요한 권한 키. "" = 과제를 볼 수 있으면 된다
    idea_ok: bool = True         # 아이디어 단계(IDEA) 과제에서도 열리는가
    selectable: tuple[str, ...] = ()   # 서버가 다시 읽을 수 있는 선택 대상 종류
    go_check: Optional[dict[str, Any]] = None  # 「이대로 진행해도 돼?」의 근거와 단추 (통합개발기준 S17, 개선안 6.1)
    route: str = "project"


_VA = "view_artifacts"

# 과제 화면 14영역 — ProjectWorkspace.tsx 의 subs 순서
PROJECT_SURFACES: tuple[Surface, ...] = (
    Surface("brief", "개요 · 근거", ("선택 문단", "연결 근거", "과제 단계"),
            "대상 사용자가 두 집단입니다. 어떤 조건을 먼저 검증할까요?", "범위 문구의 전후 비교",
            ("근거 찾기", "문구 전후 비교", "가정 검토"), selectable=("brief",),
            go_check={"evidence": ("선택 문단의 측정 조건", "연결 근거의 판", "과제 단계"),
                      "answer": "문단의 목표에 측정 조건과 종료 조건이 있는지 먼저 봅니다.", "button": "목표 문구 비교"}),
    Surface("plan", "과제 계획", ("성공 조건", "단계", "의존성", "담당"),
            "금형 전 확인할 방수 시료 검토가 비어 있습니다.", "단계 추가 초안",
            ("단계 찾기", "단계 추가 초안", "의존성 검토"), selectable=("plan_stage",)),
    Surface("spec", "목표 · 입력자료 · 산출물", ("요구 ID", "단위", "승인판", "누락 입력"),
            "목표와 시험 표의 단위가 다릅니다.", "대응표와 검토 요청",
            ("단위 대조", "누락 입력 찾기", "검토 요청 초안"), perm=_VA, idea_ok=False),
    Surface("files", "세부 산출물", ("선택 파일", "판본", "미해결 검토"),
            "이 도면은 J2 이동 전 자료입니다.", "판본 비교",
            ("판본 비교", "미해결 검토 찾기"), perm=_VA, idea_ok=False),
    Surface("flow", "AI 분석 흐름도", ("멈춘 단계", "선행 결과", "재실행 조건"),
            "파일 두 개 중 하나가 읽히지 않았습니다. 실패 단계부터 이어갈 수 있습니다.", "단계 상세 · 재실행 미리보기",
            ("실패 단계 설명", "재실행 미리보기"), idea_ok=False),
    Surface("base", "과제 기준", ("승인판", "작업안", "변경된 속성"),
            "위치 변경이 기구와 조립 도면에 연결됩니다.", "영향 항목",
            ("변경 영향 보기", "승인판 대조"), perm=_VA, idea_ok=False, selectable=("planar",)),  # 4.92.0: 평면 검토 기록(단위 13)
    Surface("props", "검토할 제안", ("받는 곳 · 기준 판", "바꿀 값", "결정 번호", "실제 변경 번호"),
            "제안한 뒤 같은 칸을 다른 사람이 먼저 고쳤습니다. 세 값을 보고 정해야 합니다.", "세 값 비교와 변경 번호 연결",
            ("반영 위치 확인", "세 값 비교", "변경 번호 찾기"), perm=_VA, idea_ok=False),
    Surface("ecad", "회로", ("부품", "네트", "요구", "데이터시트"),
            "선택한 대체품은 패키지 확인이 남았습니다.", "부품 비교표",
            ("부품 비교", "정격 확인"), perm=_VA, idea_ok=False),
    Surface("design", "설계함", ("도면 쌍", "정렬 상태", "좌표 · 공차"),
            "기준면이 달라 간섭 판정을 보류했습니다.", "정렬 보정",
            ("여유 계산", "변경안 비교", "기구 검토 요청 초안"), perm=_VA, idea_ok=False,
            go_check={"evidence": ("보드 · 하우징 판", "좌표축", "공차 · 최소 여유"),
                      "answer": "좁은 쪽 여유를 공차까지 넣어 기준과 비교합니다. 공차가 없으면 명목 여유까지만 답합니다.",
                      "button": "변경안 두 개 비교"}),
    # 4.97.0 · 단위 17: 등록한 솔리드 쌍의 정적 3D 겹침 · 접촉 · 최소 거리. 평면 결과를 이 탭의 판정으로 넓히지 않는다(개선안 6.2)
    Surface("solid", "정밀 검사", ("등록 솔리드의 판", "검사 쌍", "좌표계 · 공차 · 최소 거리"),
            "좌표계 확인 전이라 두 쌍을 미판정으로 두었습니다.", "검사 기록과 겹침 위치",
            ("겹침 · 거리 보기", "다시 검사 미리보기"), perm=_VA, idea_ok=False, selectable=("solid_check",),
            go_check={"evidence": ("검사 기록의 솔리드 판", "좌표계 확인", "공차 · 최소 거리 출처"),
                      "answer": "정적 겹침과 최단거리만 확인한 결과입니다. 삽입 경로 · 조립 순서 · 실물 조립은 따로 확인합니다.",
                      "button": "기록과 지금 솔리드 대조"}),
    Surface("fw", "펌웨어 빌드", ("보드", "핀", "소스", "빌드와 검증 로그"),
            "지난 빌드 이후 핀 2개가 바뀌었습니다.", "핀 대조 · 검증 빌드",
            ("핀 대조", "빌드 로그 설명"), perm=_VA, idea_ok=False, selectable=("fw_hex",),
            go_check={"evidence": ("핀과 동작 조건", "대상 보드판", "시험표 · 기록 승인"),
                      "answer": "빌드 성공과 이 보드판에 대한 기록 승인을 따로 확인합니다.", "button": "보드판과 HEX 대조"}),
    Surface("lab", "시험 대조", ("승인된 시험 설계", "시료", "측정 파일"),
            "비교용 측정이라 합격 판정 근거로 쓸 수 없습니다.", "조건 차이",
            ("조건 차이 보기", "단위 · 시간축 대조"), perm=_VA, idea_ok=False),
    Surface("aio", "AI 관측", ("요청 분류", "호출 횟수", "시간", "검토 판정"),
            "같은 조회가 두 번 실행됐습니다.", "집계와 원인 분해",
            ("원인 분해", "비교 실행 보기"), perm=_VA),
    Surface("buy", "구매 품의", ("승인 BOM", "재고 · 입고", "견적", "기존 전송 결과"),
            "이전 요청이 접수됐는지 확인되지 않았습니다.", "기존 전송 상태",
            ("부족분 보기", "기존 전송 상태 확인"), perm=_VA, idea_ok=False,
            go_check={"evidence": ("원래 전송 번호", "외부 응답 · 상태"),
                      "answer": "같은 품의를 다시 보내기 전에 기존 건이 접수됐는지부터 확인합니다.", "button": "기존 전송 상태 확인"}),
    Surface("history", "변경 이력", ("당시 변경", "후속 변경"),
            "이후 담당자가 바꾼 값은 유지하고 해당 문단만 되돌릴 수 있습니다.", "역변경 검토",
            ("변경 찾기", "역변경 검토")),
)

# 과제 밖 화면 — copilot.ROUTES 와 같은 이름
ROUTE_SURFACES: tuple[Surface, ...] = (
    Surface("home", "현황 홈", ("본인 마감", "미응답 요청", "열린 병목"),
            "오늘 결정이 필요한 두 건 중 한 건이 내일 시험을 막고 있습니다.", "해당 결정 카드",
            ("오늘 할 일", "병목 보기"), route="home"),
    Surface("urgent", "긴급 · 단기업무", ("열린 긴급업무", "마감", "담당"),
            "마감이 오늘인 긴급업무가 있습니다.", "긴급업무 카드", ("긴급업무 정리",), route="urgent"),
    Surface("calendar", "일정 및 달력", ("선택일", "본인 일정", "협조 가능 시간"),
            "선택한 날 시험과 검토가 30분 겹칩니다.", "충돌 비교와 이동 초안",
            ("충돌 비교", "이동 초안"), perm="view_milestones_meetings", route="calendar"),
    Surface("research", "리서치 · 근거 DB", ("근거 등급", "출처", "측정값"),
            "같은 주장에 서로 다른 측정값이 있습니다.", "근거 비교", ("근거 찾기",), perm=_VA, route="research"),
    Surface("improve", "지식 · 기준 관리", ("공식 업무", "검토", "합의", "제출본"),
            "내가 승인하면 두 과제의 다음 단계가 열립니다.", "승인 근거와 지원 후보",
            ("결정 대기 보기",), perm="lead", route="improve"),
    Surface("models", "내 AI 연결", ("연결 상태", "최근 성공"), "", "연결 정보", ("연결 확인",), route="models"),
    Surface("office", "라이브 오피스", ("실행 중인 작업",), "", "작업 패널", ("작업 보기",), route="office"),
    Surface("settings", "내 설정", ("메일 계정", "서명"), "", "설정 화면", ("설정 열기",), route="settings"),
    # 주간보고는 독립 화면이 아니다. 단위 15(Platform 4.94.0): 현황 홈 주간보고 초안 카드의 「이대로 진행해도 돼?」가
    # 이 정의의 근거 · 답 · 단추를 쓴다(core/weekly_links.py check, GET /api/weekly/me/check).
    Surface("weekly", "주간보고", ("본인의 확정 근거", "지난주 계획"),
            "두 건은 검토까지 끝났고, 한 건은 실물 확인이 남았습니다.", "본인 보고 양식",
            ("실적 · 계획 나누기",), route="weekly",
            go_check={"evidence": ("본인 기여", "시료 · 시험 기록", "제출 상태"),
                      "answer": "검토 완료와 실물 시험 기록을 나눠 봅니다. 기록이 없는 줄은 다음 주 계획으로 둡니다.",
                      "button": "이 두 줄만 비교"}),
)

PROJECT_TAB_IDS: tuple[str, ...] = tuple(s.id for s in PROJECT_SURFACES)
_BY_TAB = {s.id: s for s in PROJECT_SURFACES}
_BY_ROUTE = {s.id: s for s in ROUTE_SURFACES}


def surface(route: str, tab: str = "") -> Optional[Surface]:
    """화면과 하위 탭으로 정의를 찾는다. 과제 화면에서 탭을 모르면 개요 · 근거로 본다."""
    if route == "project":
        return _BY_TAB.get(tab or "brief")
    return _BY_ROUTE.get(route or "home")


def can_open(s: Surface, can: Callable[[str], bool], *, is_lead: bool = False, idea: bool = False) -> bool:
    if idea and not s.idea_ok:
        return False
    if s.perm == "lead":
        return is_lead
    return not s.perm or bool(can(s.perm))


def open_tabs(can: Callable[[str], bool], *, idea: bool = False) -> tuple[str, ...]:
    """이 사람이 열 수 있는 과제 탭. 열 수 없는 탭은 코파일럿 도구 후보에서 뺀다(통합개발기준 2.3)."""
    return tuple(s.id for s in PROJECT_SURFACES if can_open(s, can, idea=idea))


def label(route: str, tab: str = "") -> str:
    s = surface(route, tab)
    return s.label if s else "현재 화면"


def describe(route: str, tab: str = "") -> dict[str, Any]:
    """모델에 넘길 화면 설명(근거 묶음의 공통 부분). 문장이 짧아 토큰 부담이 작다."""
    s = surface(route, tab)
    if not s:
        return {}
    out: dict[str, Any] = {"screen": s.label, "read_first": list(s.reads), "returns_to": s.runs_at, "actions": list(s.actions)}
    return out


@dataclass
class GoCheck:
    screen: str
    evidence: list[str] = field(default_factory=list)
    answer: str = ""
    button: str = ""


def go_check(route: str, tab: str = "") -> Optional[GoCheck]:
    """「이대로 진행해도 돼?」를 화면마다 다른 근거와 단추로 바꾼다(S17). 정의가 없으면 None."""
    s = surface(route, tab)
    if not s or not s.go_check:
        return None
    g = s.go_check
    return GoCheck(screen=s.label, evidence=list(g["evidence"]), answer=str(g["answer"]), button=str(g["button"]))


def as_rows() -> list[dict[str, Any]]:
    """시험 · 문서용 전체 표."""
    return [{"id": s.id, "route": s.route, "label": s.label, "reads": list(s.reads), "runs_at": s.runs_at,
             "perm": s.perm, "idea_ok": s.idea_ok, "selectable": list(s.selectable), "go_check": bool(s.go_check)}
            for s in (*PROJECT_SURFACES, *ROUTE_SURFACES)]
