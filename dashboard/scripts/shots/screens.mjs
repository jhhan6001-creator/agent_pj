// 4.12.1 (계획안 14.2): 캡처 화면 목록. 주소 · 준비 동작은 합성 자료(fixtures) 기준이다.
const P = "P-SYN-001"; // 정식 과제(합성)
const IDEA = "P-SYN-004"; // 발의 단계 과제(합성)
// 4.19.0: 모바일 코파일럿은 머리줄 단추. 이전 판(떠 있는 단추)을 --dist 로 비교할 때도 같은 목록을 쓴다
const COPILOT_BTN = "[data-copilot-open], .mobile-ai-fab button";
// 4.30.0: 지식·기준 관리 › 관제의 구역 (짧은 이름, 목차에 적힌 말)
const ADMIN = [["quality", "코파일럿 품질"], ["monitor", "시스템 관제"], ["providers", "AI 연결 현황"], ["rag", "지식창고"], ["cost", "API 비용"], ["access", "팀원 · 권한 설정"], ["vault", "사내 기준 자료실"], ["toolchain", "공학 툴체인"], ["weekly", "주간보고 취합"]];
// 4.84.0: 코파일럿에 한마디 보내고 답을 기다린다
const SAY = (text) => [{ fill: ["textarea[aria-label='코파일럿에게 보낼 말']", text] }, { press: "Enter", wait: 900 }];
const tab = (name) => ({ projectView: name, wait: 700 });
const DOC = [tab("목표 · 입력자료 · 산출물"), { selector: ".shelf button:has-text('정전류 구동 회로')", wait: 700 }]; // 휴대폰: 산출물을 시트로 연다
// 4.30.0: 공학 탭 세 개와 자료가 쌓였을 때의 화면. PC · 휴대폰이 같은 목록을 쓴다
const FULL = [
  { name: "ws-baseline", hash: `p/${P}`, scenario: "baseline", steps: [tab("과제 기준")], must: [".base-top", ".rig-table"] }, // Engine 4.14.0
  { name: "ws-baseline-link", hash: `p/${P}`, scenario: "baseline-link", steps: [tab("과제 기준")], must: [".base-check"] }, // Engine 4.15.0: 부품 교체 검토
  { name: "ws-baseline-read", hash: `p/${P}`, scenario: "baseline-link", steps: [tab("과제 기준"), { selector: "button:has-text('회로 자료 읽기')", wait: 600 }], must: [".link-pick"] },
  { name: "ws-ai-observe", hash: `p/${P}`, scenario: "ai-observe", steps: [tab("AI 관측"), { selector: ".aio-table .base-open:has-text('첫 실행')", wait: 600 }], must: [".aio-table", ".aio-answer"] }, // Engine 4.17.0: AI 관측
  { name: "ws-lab", hash: `p/${P}`, scenario: "lab", steps: [tab("시험 대조"), { selector: ".lab-table .base-open:has-text('B-02')", wait: 700 }], must: [".lab-table", ".lab-wave"] }, // Engine 4.16.0: 시험 대조
  { name: "ws-circuit", hash: `p/${P}`, scenario: "bench", steps: [tab("회로")], must: [".rig"] },
  { name: "ws-design", hash: `p/${P}`, scenario: "bench", steps: [tab("설계함")], must: [".rig"] },
  { name: "ws-firmware", hash: `p/${P}`, scenario: "bench", steps: [tab("펌웨어")], must: [".rig"] },
  { name: "ws-stopped", hash: `p/${P}`, scenario: "flow42", must: ["[data-run-health]"] }, // 마지막 실행이 멈춘 과제
  { name: "flow-stopped", hash: `p/${P}`, scenario: "flow42", steps: [tab("AI 분석 흐름도")], must: [".flow-stage, .flow-list"] },
  { name: "plan-review", hash: `p/${P}`, scenario: "plan-review", steps: [tab("과제 계획")], must: [".plan-course"] },
  { name: "studio-many", hash: `p/${P}`, scenario: "studio", steps: [tab("목표 · 입력자료 · 산출물")] },
  { name: "idea-many", hash: `p/${IDEA}`, scenario: "idea", must: [".idea-doc"] },
  { name: "rules", hash: "research/rules" },
  { name: "reference", hash: "research/reference" },
];
export const SCREENS = {
  desktop: [
    { name: "desk", hash: "home" },
    { name: "desk-calendar", hash: "home", scenario: "home-calendar", must: [".hcal-grid"] }, // 4.69.0 UX-01: 일정 판 · 축약 달력
    // 4.19.0 상황별 첫 화면: 팀장 정상(desk) 외에 팀원 · 빈 목록 · 권한 거부 · 지연. must 는 있어야 할 제목 · 첫 행동
    { name: "desk-member", hash: "home", scenario: "member" },
    { name: "desk-empty", hash: "home", scenario: "empty" },
    { name: "desk-denied", hash: "home", scenario: "denied", must: ["[aria-label='내 업무 데스크']"], expect: ["403"] },
    { name: "desk-slow", hash: "home", scenario: "slow", must: ["text=불러오는 중입니다"] },
    { name: "team", hash: "home", steps: [{ click: "팀 전체 현황" }] },
    { name: "team-many", hash: "home", scenario: "team-many", steps: [{ click: "팀 전체 현황" }], must: [".bench-tick"] }, // 4.30.0: 과제 12건 · 다섯 상태
    { name: "team-empty", hash: "home", scenario: "empty", steps: [{ click: "팀 전체 현황" }], must: ["text=아직 정식 과제가 없습니다"] },
    // 4.29.0 (ADR 049): 썸네일 · 변경 이력 · 내 계정
    { name: "team-grid", hash: "home", steps: [{ click: "팀 전체 현황" }, { selector: "main button:has-text('그림')" }] },
    { name: "account", hash: "home", steps: [{ selector: "aside button[aria-haspopup=dialog]", wait: 400 }] },
    { name: "history", hash: "history" },
    { name: "ws-history", hash: `p/${P}`, steps: [tab("변경 이력")] },
    { name: "thumb", hash: `p/${P}`, steps: [{ selector: "main button[aria-label*='썸네일']", wait: 400 }] },
    { name: "ws-brief", hash: `p/${P}` },
    { name: "ws-plan", hash: `p/${P}`, steps: [tab("과제 계획")] },
    { name: "ws-spec", hash: `p/${P}`, steps: [tab("목표 · 입력자료 · 산출물")] },
    { name: "ws-files", hash: `p/${P}`, steps: [tab("세부 산출물")] },
    { name: "ws-flow", hash: `p/${P}`, steps: [tab("AI 분석 흐름도")] },
    { name: "files-many", hash: `p/${P}`, scenario: "results", steps: [tab("세부 산출물")] }, // 4.30.0: 산출물 · 근거 · 긴급업무가 쌓인 팀
    { name: "idea", hash: `p/${IDEA}` },
    { name: "research", hash: "research" },
    { name: "research-many", hash: "research", scenario: "results" },
    { name: "urgent", hash: "urgent" },
    { name: "urgent-many", hash: "urgent", scenario: "results" },
    { name: "cal-month", hash: "calendar", steps: [{ click: "월간" }] },
    { name: "cal-week", hash: "calendar", steps: [{ click: "주간" }] },
    { name: "cal-list", hash: "calendar", steps: [{ click: "목록" }] },
    { name: "cal-annual", hash: "calendar", steps: [{ click: "연간" }] },
    { name: "cal-busy", hash: "calendar", scenario: "calendar-busy", steps: [{ click: "월간" }] }, // 4.26.0: 긴 제목 · 긴 과제명
    { name: "cal-busy-annual", hash: "calendar", scenario: "calendar-busy", steps: [{ click: "연간" }] },
    { name: "drawer", hash: "calendar", steps: [{ selector: ".fc-event" }] },
    { name: "improve-inbox", hash: "improve", scenario: "admin" },
    ...ADMIN.map(([name, label]) => ({ name: `admin-${name}`, hash: "improve", scenario: "admin", steps: [{ click: "관제" }, { section: label }] })),
    { name: "models", hash: "models" },
    { name: "models-on", hash: "models", scenario: "connected" }, // 4.30.0: 내 PC와 구독이 이어진 상태
    { name: "settings", hash: "settings" },
    { name: "memory", hash: "settings", scenario: "memory", steps: [{ selector: "#settings-memory .mem-list li:has-text('평균') button[title='고치기']" }], must: [".mem-edit textarea", "text=기억할 내용"] }, // 4.84.0 내 기억
    { name: "office", hash: "office", scenario: "runs" },
    ...FULL,
    { name: "login", hash: "home", session: false, expect: ["401"] },
    { name: "boot", hash: "", boot: true, expect: ["ERR_FAILED"] },
    { name: "copilot", hash: "home", steps: [{ press: "Control+k" }] },
    { name: "copilot-memory", hash: `p/${P}`, scenario: "memory", steps: [{ press: "Control+k" }, ...SAY("앞으로 결론부터 말해줘")], must: ["[data-memory=saved]"] }, // 4.84.0 기억 카드
    { name: "copilot-memory-ask", hash: `p/${P}`, scenario: "memory-ask", steps: [{ press: "Control+k" }, ...SAY("아니야, 우리 팀은 LED 전류를 mA가 아니라 정격 대비 %로 적어")], must: ["[data-memory=proposed]"] },
    { name: "modal", hash: "home", steps: [{ click: "새 과제" }] },
    { name: "review", hash: `p/${P}`, scenario: "flow42", steps: [tab("회로"), { click: "변경점 검토", wait: 700 }], must: [".rev-index"] },
  ],
  mobile: [
    { name: "today", hash: "home" },
    { name: "today-calendar", hash: "home", scenario: "home-calendar", must: [".hcal-grid"] }, // 4.69.0 UX-01
    { name: "today-member", hash: "home", scenario: "member" },
    { name: "today-empty", hash: "home", scenario: "empty" },
    { name: "today-denied", hash: "home", scenario: "denied", must: ["[aria-label='내 업무 데스크']"], expect: ["403"] },
    { name: "today-slow", hash: "home", scenario: "slow", must: ["text=불러오는 중입니다"] },
    { name: "team", hash: "home", steps: [{ click: "팀 전체 현황" }], must: ["text=최근 AI 결과"] },
    { name: "team-many", hash: "home", scenario: "team-many", steps: [{ click: "팀 전체 현황" }] },
    { name: "projects", hash: "projects" },
    { name: "account", hash: "home", steps: [{ selector: "header [aria-label^='내 계정']", wait: 700 }] },
    { name: "history", hash: "history" },
    { name: "ws-history", hash: `p/${P}`, steps: [tab("변경 이력")] },
    { name: "ws-brief", hash: `p/${P}` },
    { name: "ws-plan", hash: `p/${P}`, steps: [tab("과제 계획")] },
    { name: "ws-spec", hash: `p/${P}`, steps: [tab("목표 · 입력자료 · 산출물")] },
    { name: "ws-files", hash: `p/${P}`, steps: [tab("세부 산출물")] },
    { name: "ws-flow", hash: `p/${P}`, steps: [tab("AI 분석 흐름도")] },
    { name: "files-many", hash: `p/${P}`, scenario: "results", steps: [tab("세부 산출물")] },
    { name: "idea", hash: `p/${IDEA}` },
    { name: "research", hash: "research" },
    { name: "research-many", hash: "research", scenario: "results" },
    { name: "urgent", hash: "urgent" },
    { name: "urgent-many", hash: "urgent", scenario: "results" },
    { name: "cal-list", hash: "calendar" },
    { name: "cal-month", hash: "calendar", steps: [{ click: "월간" }] },
    { name: "cal-annual", hash: "calendar", steps: [{ click: "연간" }] },
    { name: "cal-busy", hash: "calendar", scenario: "calendar-busy", steps: [{ click: "월간" }] },
    { name: "improve", hash: "improve", scenario: "admin" },
    { name: "models", hash: "models" },
    { name: "models-on", hash: "models", scenario: "connected" },
    { name: "settings", hash: "settings" },
    { name: "memory", hash: "settings", scenario: "memory", steps: [{ selector: "#settings-memory .mem-list li:has-text('평균') button[title='고치기']" }], must: [".mem-edit textarea", "text=기억할 내용"] }, // 4.84.0 내 기억
    { name: "office", hash: "office", scenario: "runs" },
    { name: "more", hash: "more", must: ["text=내 AI 연결"] },
    ...FULL,
    { name: "login", hash: "home", session: false, expect: ["401"] },
    { name: "boot", hash: "", boot: true, expect: ["ERR_FAILED"] },
    { name: "copilot", hash: "home", steps: [{ selector: COPILOT_BTN }] },
    { name: "copilot-memory", hash: `p/${P}`, scenario: "memory", steps: [{ selector: COPILOT_BTN }, ...SAY("앞으로 결론부터 말해줘")], must: ["[data-memory=saved]"] },
    { name: "command", hash: "home", steps: [{ selector: COPILOT_BTN }, { click: "과제를 골라 AI 지시" }] },
    { name: "sheet", hash: "calendar", steps: [{ selector: ".agenda-row" }] },
    // 4.30.0: 시트와 그 위에 겹쳐 여는 것들
    { name: "deck", hash: "home", scenario: "team-many", steps: [{ click: "팀 전체 현황" }, { selector: "button:has-text('오늘의 판단함')", wait: 700 }], must: [".deck-card"] },
    { name: "doc", hash: `p/${P}`, scenario: "flow42", steps: DOC, must: [".sheet-scroll"] },
    { name: "review", hash: `p/${P}`, scenario: "flow42", steps: [...DOC, { click: "변경점 검토", wait: 900 }], must: [".rev-index"] },
    { name: "slides-full", hash: `p/${P}`, scenario: "studio", steps: [tab("목표 · 입력자료 · 산출물"), { selector: "[aria-label='크게 보기']", wait: 400 }], must: ["[aria-label='크게 보기 닫기']"] },
  ],
};

// 곱하는 조건(밝은 판, 계획안 14.2)
export const EXTRA = [
  // 4.30.0: 1920px 화면을 반으로 나눈 창(960px)을 더했다. 관리 표와 달력 칸이 여기서 가장 좁다
  { label: "w960", size: { width: 960, height: 900 }, kind: "desktop", screens: ["desk", "team", "ws-brief", "ws-design", "ws-firmware", "cal-month", "cal-week", "cal-annual", "admin-monitor", "admin-providers", "admin-access", "settings"] },
  { label: "w1024", size: { width: 1024, height: 768 }, kind: "desktop", screens: ["desk", "ws-brief", "cal-month", "copilot", "ws-circuit", "flow-stopped", "idea-many", "admin-toolchain"] },
  { label: "w320", size: { width: 320, height: 640 }, kind: "mobile", screens: ["today", "ws-brief", "cal-list", "copilot", "ws-firmware", "idea-many", "rules", "account"] },
  { label: "zoom200", size: { width: 720, height: 450 }, scale: 2, kind: "desktop", screens: ["desk", "ws-brief", "cal-month", "models"] },
  { label: "font-large", size: { width: 1440, height: 900 }, font: "large", kind: "desktop", screens: ["desk", "ws-brief", "cal-month", "models", "team", "ws-circuit", "flow-stopped"] },
  { label: "reduced-motion", size: { width: 1440, height: 900 }, reducedMotion: true, kind: "desktop", screens: ["desk", "copilot"] },
  { label: "reduced-transparency", size: { width: 1440, height: 900 }, reducedTransparency: true, kind: "desktop", screens: ["copilot", "modal"], mobileScreens: ["sheet"] },
  { label: "forced-colors", size: { width: 1440, height: 900 }, forcedColors: true, kind: "desktop", screens: ["desk", "ws-brief", "modal"] },
];
