// 4.12.1 (계획안 14.2): 캡처 화면 목록. 주소 · 준비 동작은 합성 자료(fixtures) 기준이다.
const P = "P-SYN-001"; // 정식 과제(합성)
const IDEA = "P-SYN-004"; // 발의 단계 과제(합성)
// 4.19.0: 모바일 코파일럿은 머리줄 단추. 이전 판(떠 있는 단추)을 --dist 로 비교할 때도 같은 목록을 쓴다
const COPILOT_BTN = "[data-copilot-open], .mobile-ai-fab button";
// 4.30.0: 지식·기준 관리 › 관제의 구역 (짧은 이름, 목차에 적힌 말)
const ADMIN = [["quality", "코파일럿 품질"], ["monitor", "시스템 관제"], ["providers", "AI 연결 현황"], ["rag", "지식창고"], ["cost", "API 비용"], ["access", "팀원 · 권한 설정"], ["vault", "사내 기준 자료실"], ["toolchain", "공학 툴체인"]];
export const SCREENS = {
  desktop: [
    { name: "desk", hash: "home" },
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
    { name: "ws-history", hash: `p/${P}`, steps: [{ selector: `[role=tab]:has-text("변경 이력")` }] },
    { name: "thumb", hash: `p/${P}`, steps: [{ selector: "main button[aria-label*='썸네일']", wait: 400 }] },
    { name: "ws-brief", hash: `p/${P}` },
    { name: "ws-plan", hash: `p/${P}`, steps: [{ selector: `[role=tab]:has-text("과제 계획")` }] },
    { name: "ws-spec", hash: `p/${P}`, steps: [{ selector: `[role=tab]:has-text("목표 · 입력자료 · 산출물")` }] },
    { name: "ws-files", hash: `p/${P}`, steps: [{ selector: `[role=tab]:has-text("세부 산출물")` }] },
    { name: "ws-flow", hash: `p/${P}`, steps: [{ selector: `[role=tab]:has-text("AI 분석 흐름도")` }] },
    { name: "files-many", hash: `p/${P}`, scenario: "results", steps: [{ selector: `[role=tab]:has-text("세부 산출물")` }] }, // 4.30.0: 산출물 · 근거 · 긴급업무가 쌓인 팀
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
    ...ADMIN.map(([name, label]) => ({ name: `admin-${name}`, hash: "improve", scenario: "admin", steps: [{ click: "관제" }, { click: label }] })),
    { name: "models", hash: "models" },
    { name: "models-on", hash: "models", scenario: "connected" }, // 4.30.0: 내 PC와 구독이 이어진 상태
    { name: "settings", hash: "settings" },
    { name: "office", hash: "office" },
    { name: "login", hash: "home", session: false, expect: ["401"] },
    { name: "boot", hash: "", boot: true, expect: ["ERR_FAILED"] },
    { name: "copilot", hash: "home", steps: [{ press: "Control+k" }] },
    { name: "modal", hash: "home", steps: [{ click: "새 과제" }] },
  ],
  mobile: [
    { name: "today", hash: "home" },
    { name: "today-member", hash: "home", scenario: "member" },
    { name: "today-empty", hash: "home", scenario: "empty" },
    { name: "today-denied", hash: "home", scenario: "denied", must: ["[aria-label='내 업무 데스크']"], expect: ["403"] },
    { name: "today-slow", hash: "home", scenario: "slow", must: ["text=불러오는 중입니다"] },
    { name: "team", hash: "home", steps: [{ click: "팀 전체 현황" }], must: ["text=최근 AI 결과"] },
    { name: "team-many", hash: "home", scenario: "team-many", steps: [{ click: "팀 전체 현황" }] },
    { name: "projects", hash: "projects" },
    { name: "account", hash: "home", steps: [{ selector: "header [aria-label^='내 계정']", wait: 700 }] },
    { name: "history", hash: "history" },
    { name: "ws-history", hash: `p/${P}`, steps: [{ selector: `[role=tab]:has-text("변경 이력")` }] },
    { name: "ws-brief", hash: `p/${P}` },
    { name: "ws-plan", hash: `p/${P}`, steps: [{ selector: `[role=tab]:has-text("과제 계획")` }] },
    { name: "ws-spec", hash: `p/${P}`, steps: [{ selector: `[role=tab]:has-text("목표 · 입력자료 · 산출물")` }] },
    { name: "ws-files", hash: `p/${P}`, steps: [{ selector: `[role=tab]:has-text("세부 산출물")` }] },
    { name: "ws-flow", hash: `p/${P}`, steps: [{ selector: `[role=tab]:has-text("AI 분석 흐름도")` }] },
    { name: "files-many", hash: `p/${P}`, scenario: "results", steps: [{ selector: `[role=tab]:has-text("세부 산출물")` }] },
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
    { name: "more", hash: "more", must: ["text=내 AI 연결"] },
    { name: "login", hash: "home", session: false, expect: ["401"] },
    { name: "boot", hash: "", boot: true, expect: ["ERR_FAILED"] },
    { name: "copilot", hash: "home", steps: [{ selector: COPILOT_BTN }] },
    { name: "command", hash: "home", steps: [{ selector: COPILOT_BTN }, { click: "AI에게 지시" }] },
    { name: "sheet", hash: "calendar", steps: [{ selector: ".fc-event, .fc-list-event" }] },
  ],
};

// 곱하는 조건(밝은 판, 계획안 14.2)
export const EXTRA = [
  { label: "w1024", size: { width: 1024, height: 768 }, kind: "desktop", screens: ["desk", "ws-brief", "cal-month", "copilot"] },
  { label: "w320", size: { width: 320, height: 640 }, kind: "mobile", screens: ["today", "ws-brief", "cal-list", "copilot"] },
  { label: "zoom200", size: { width: 720, height: 450 }, scale: 2, kind: "desktop", screens: ["desk", "ws-brief", "cal-month", "models"] },
  { label: "font-large", size: { width: 1440, height: 900 }, font: "large", kind: "desktop", screens: ["desk", "ws-brief", "cal-month", "models"] },
  { label: "reduced-motion", size: { width: 1440, height: 900 }, reducedMotion: true, kind: "desktop", screens: ["desk", "copilot"] },
  { label: "reduced-transparency", size: { width: 1440, height: 900 }, reducedTransparency: true, kind: "desktop", screens: ["copilot", "modal"], mobileScreens: ["sheet"] },
  { label: "forced-colors", size: { width: 1440, height: 900 }, forcedColors: true, kind: "desktop", screens: ["desk", "ws-brief", "modal"] },
];
