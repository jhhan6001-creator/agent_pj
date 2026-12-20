// Platform 4.2.0 · 능동형 코파일럿 L1 텔레메트리
//  · 화면(메뉴 · 과제 · 하위 탭)별 체류 시간과 클릭 · 키 입력 "횟수"만 모은다. 입력 문장 · 파일 내용 · 화면 글자는 담지 않는다
//  · 탭이 가려지면(document.hidden) 시간을 멈추고, 3초 미만 체류는 잡음으로 보고 보내지 않는다
//  · 12초마다, 또는 화면이 바뀔 때 묶어서 보낸다 (fetch keepalive · 실패는 조용히 버린다)
import { sendCopilotTelemetry, type CopilotTelemetryEvent } from "../api/client";
import { currentProjectView, VIEW_CHANGE_EVENT } from "./copilotBus";

const FLUSH_MS = 12_000;
const MIN_DWELL_MS = 3_000;
const MAX_BUFFER = 20;

interface View { route: string; projectId: string; tab: string }

let cur: View = { route: "home", projectId: "", tab: "" };
let segStart = 0; // 지금 보이는 구간의 시작 시각 (가려져 있으면 0)
let acc = 0; // 이 화면에서 쌓인 보이는 시간
let interactions = 0;
let buffer: CopilotTelemetryEvent[] = [];
let started = 0; // 참조 수 (StrictMode 이중 마운트 대비)
let timer: number | undefined;

const now = () => Date.now();
const visible = () => typeof document === "undefined" || !document.hidden;

function base(kind: CopilotTelemetryEvent["event_kind"]): CopilotTelemetryEvent {
  const ev: CopilotTelemetryEvent = { event_kind: kind, route: cur.route, ts: new Date().toISOString() };
  if (cur.projectId) ev.project_id = cur.projectId;
  if (cur.tab) ev.tab = cur.tab;
  return ev;
}

function push(ev: CopilotTelemetryEvent): void {
  buffer.push(ev);
  if (buffer.length > MAX_BUFFER) buffer = buffer.slice(-MAX_BUFFER);
}

/** 지금 화면의 체류 구간을 닫는다. 3초 미만은 버린다 */
function closeSegment(): void {
  const t = now();
  const dwell = acc + (segStart ? t - segStart : 0);
  if (dwell >= MIN_DWELL_MS) push({ ...base("dwell"), dwell_ms: Math.round(dwell), interactions });
  acc = 0;
  interactions = 0;
  segStart = visible() ? t : 0;
}

function flush(): void {
  if (!buffer.length) return;
  const batch = buffer;
  buffer = [];
  sendCopilotTelemetry(batch);
}

/** 화면이 바뀌었다 (메뉴 · 과제 · 하위 탭). 직전 체류를 닫고 새 화면 진입(nav)을 알린 뒤 바로 보낸다 */
export function setTelemetryView(route: string, projectId = "", tab?: string): void {
  const t = tab ?? (projectId ? currentProjectView(projectId).tab : "");
  const next: View = { route: route || "home", projectId: projectId || "", tab: t || "" };
  if (next.route === cur.route && next.projectId === cur.projectId && next.tab === cur.tab) return;
  if (started) closeSegment();
  cur = next;
  if (!started) return;
  push(base("nav"));
  flush();
}

const onVisibility = () => {
  if (document.hidden) {
    if (segStart) acc += now() - segStart;
    segStart = 0;
    closeSegment();
    flush(); // 탭을 떠날 때 남은 것을 보낸다 (keepalive)
  } else {
    segStart = now();
  }
};
const onInteract = () => { if (visible()) interactions += 1; };
const onViewChange = (e: Event) => {
  const d = (e as CustomEvent<{ projectId: string; tab: string }>).detail;
  if (d && d.projectId && d.projectId === cur.projectId) setTelemetryView(cur.route, cur.projectId, d.tab);
};
const onPageHide = () => { closeSegment(); flush(); };

/** 한 번만 켠다. 반환 함수로 끈다 */
export function startCopilotTelemetry(): () => void {
  if (typeof window === "undefined") return () => undefined;
  started += 1;
  if (started === 1) {
    segStart = visible() ? now() : 0;
    acc = 0;
    interactions = 0;
    document.addEventListener("visibilitychange", onVisibility);
    window.addEventListener("pointerdown", onInteract, { passive: true, capture: true });
    window.addEventListener("keydown", onInteract, { passive: true, capture: true });
    window.addEventListener(VIEW_CHANGE_EVENT, onViewChange);
    window.addEventListener("pagehide", onPageHide);
    timer = window.setInterval(() => {
      if (!visible()) return;
      closeSegment();
      flush();
    }, FLUSH_MS);
  }
  return () => {
    started = Math.max(0, started - 1);
    if (started > 0) return;
    window.clearInterval(timer);
    document.removeEventListener("visibilitychange", onVisibility);
    window.removeEventListener("pointerdown", onInteract, { capture: true });
    window.removeEventListener("keydown", onInteract, { capture: true });
    window.removeEventListener(VIEW_CHANGE_EVENT, onViewChange);
    window.removeEventListener("pagehide", onPageHide);
    closeSegment();
    flush();
  };
}

// A render alone does not count as seen. Pause the continuous second on tab hide.
export function observeSuggestion(el: HTMLElement, send: () => void) {
  if (typeof IntersectionObserver === "undefined") return () => {};
  let shown = false, done = false, timeout = 0;
  function update() {
    window.clearTimeout(timeout);
    if (shown && visible() && !done) timeout = window.setTimeout(() => {
      if (!el.isConnected || !visible()) return;
      done = true;
      send();
    }, 1000);
  }
  const observer = new IntersectionObserver(([entry]) => {
    shown = entry.intersectionRatio >= .5;
    update();
  }, {threshold: .5});
  observer.observe(el);
  document.addEventListener("visibilitychange", update);
  return () => {
    window.clearTimeout(timeout);
    observer.disconnect();
    document.removeEventListener("visibilitychange", update);
  };
}
