// Platform 1.7.0 모바일 전용 「오늘의 판단함」 — 승인 대기 · 보완 필요 · 병목 확인 건을 한 장씩 넘기는 카드
//  - 엄지 영역 하단 버튼 [보완 요청]/[승인] (병목은 [팀장 개입]/[해소]) 또는 좌우 스와이프
//  - 되돌리기 어려운 처리는 5초 [실행 취소] 토스트 뒤에 서버에 확정 + 진동(승인 · 해소는 success, 보완 · 개입 · 다음은 confirm — lib/haptics.ts)
//  - 화면 끝 24px 에서 시작한 몸짓과 대각선 이동은 받지 않는다(iOS 뒤로가기 · 세로 스크롤 우선)
//  - 4.30.0 (ADR 050): 뒤에 남은 장의 가장자리가 보인다. 밀거나 단추를 누르면 카드가 그쪽으로 빠지고 다음 장이 올라온다.
//    손을 놓았는데 모자라면 밀던 속도를 이어받아 제자리로 돌아온다. 여는 단추는 휴대폰 현황의 채운 단추 하나다
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { api, dayWord, type BnList, type Bottleneck, type PendingAction } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { ReviseSheet } from "./GateSheets";
import MobileBottomSheet from "./MobileBottomSheet";
import { SWIPE_THRESHOLD, dampen, isFlick, lockAxis, startsAtEdge, useUndo } from "./SwipeableRow";
import { motionToken } from "../lib/flip";
import { prefersReducedMotion } from "../lib/motion";
import { toMs } from "../lib/motionMath";
import { requestProjectTab } from "../lib/copilotBus";
import { pendingTab, pendingWhy } from "../lib/homeSignals";
import { leave, settle, Velocity } from "../lib/spring";
import FxArt from "./fx/FxArt";
import { haptic } from "../lib/haptics";
import { IconApprove } from "./icons/AxIcons";
import { PendingWord } from "./ListRows";
import { ProjectThumb, ProjectTag } from "./ProjectThumb";
import { Empty, Word, clean } from "./ui";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;
export type DeckCard =
  | { key: string; kind: "gate"; a: PendingAction }
  | { key: string; kind: "review"; a: PendingAction }
  | { key: string; kind: "bn"; b: Bottleneck };

/** 판단함 카드 순서: 승인 대기 → 빨간 병목 → 보완 필요 → 그 밖의 병목(예정일 초과 · 경보만) — 순수 함수 */
export function deckCards(pending: PendingAction[], bn: Bottleneck[], canGate: boolean, canBn: boolean): DeckCard[] {
  const gates = pending.filter((a) => a.kind === "gate" && a.can_approve && canGate).map((a) => ({ key: `approve:${a.project_id}`, kind: "gate" as const, a }));
  const reviews = pending.filter((a) => a.kind !== "gate").map((a) => ({ key: `review:${a.project_id}`, kind: "review" as const, a }));
  const bns = canBn ? bn.filter((b) => b.alert || b.overdue) : [];
  const red = bns.filter((b) => b.alert === "red").map((b) => ({ key: `bn:${b.id}`, kind: "bn" as const, b }));
  const rest = bns.filter((b) => b.alert !== "red").map((b) => ({ key: `bn:${b.id}`, kind: "bn" as const, b }));
  return [...gates, ...red, ...reviews, ...rest];
}

/** 카드가 떠나는 처리인지: 승인 · 해소 · 개입 요청 · 다음은 떠나고, 보완 메모를 쓰거나 과제를 여는 동안에는 남는다 */
const departs = (c: DeckCard, dir: 1 | -1) => (dir > 0 ? c.kind !== "review" : c.kind !== "gate");
const THROW = SWIPE_THRESHOLD * 1.2;
const at = (x: number) => `translate3d(${x}px,0,0) rotate(${x / 40}deg)`;


export default function DecisionDeck({ pending, bn, toast, onOpen, reload }: {
  pending: PendingAction[]; bn: BnList | null; toast: Toast; onOpen: (id: string) => void; reload: () => void;
}) {
  const { can } = useAuth();
  const undo = useUndo();
  const [open, setOpen] = useState(false);
  const [skipped, setSkipped] = useState<string[]>([]);
  const [revise, setRevise] = useState<PendingAction | null>(null);
  const [x, setX] = useState(0);
  const box = useRef<HTMLDivElement>(null);
  const vel = useRef(new Velocity());
  const start = useRef<{ x: number; y: number } | null>(null);
  const axis = useRef<"x" | "y" | null>(null);

  const all = useMemo(() => deckCards(pending, bn?.items ?? [], can("approve_gates"), !!bn?.can_report), [pending, bn, can]);
  const due = all.filter((c) => !undo.pending(c.key)); // 아직 판단하지 않은 것. 「다음」으로 넘긴 카드도 남아 있다
  const cards = due.filter((c) => !skipped.includes(c.key));
  const card = cards[0];
  // 이번 화면에서 처리한(밀어 낸) 장수. 5초 뒤 확정되면 목록에서 빠지므로 가장 큰 값을 기억한다
  const [handled, setHandled] = useState(0);
  const pendingNow = all.length - due.length;
  useEffect(() => { setHandled((n) => Math.max(n, pendingNow)); }, [pendingNow]);
  const cheered = useRef(false);
  useEffect(() => {
    if (open && !due.length && handled > 0 && !cheered.current) { cheered.current = true; haptic("success"); }
    if (due.length) cheered.current = false;
  }, [open, due.length, handled]);
  // 앞 장이 떠난 뒤에만 다음 장이 올라온다(처음 열 때는 시트가 이미 움직인다)
  const last = useRef("");
  useLayoutEffect(() => {
    const prev = last.current;
    last.current = open && card ? card.key : "";
    if (!prev || !card || prev === card.key || prefersReducedMotion()) return;
    box.current?.animate([{ transform: "translate3d(0,10px,0) scale(0.965)" }, { transform: "none" }], { duration: toMs(motionToken("--dur-move", "280ms")), easing: motionToken("--ease-out", "ease-out") });
  }, [card?.key, open]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!all.length) return null;

  const openPending = (a: PendingAction) => { setOpen(false); requestProjectTab(a.project_id, pendingTab(a)); onOpen(a.project_id); };
  const next = (c: DeckCard) => setSkipped((s) => [...s, c.key]);
  const right = (c: DeckCard) => {
    haptic(c.kind === "review" ? "confirm" : "success");
    if (c.kind === "gate") undo.schedule(c.key, `'${c.a.project_name}' 승인`, async () => {
      const r = await api.approve(c.a.project_id);
      toast(`승인했습니다${r.slack_delivery?.status === "queued" ? " · Slack 스레드 알림을 보내는 중입니다" : ""}.`, "ok");
    });
    else if (c.kind === "bn") undo.schedule(c.key, `'${c.b.title}' 해소 처리`, async () => {
      await api.resolveBottleneck(c.b.id, "모바일 판단함에서 해소 처리");
      toast("병목을 해소 처리했습니다.", "ok");
    });
    else openPending(c.a);
  };
  const left = (c: DeckCard) => {
    haptic("confirm");
    if (c.kind === "gate") setRevise(c.a);
    else if (c.kind === "bn" && c.b.status !== "escalated") undo.schedule(c.key, `'${c.b.title}' 팀장 개입 요청`, async () => {
      await api.updateBottleneck(c.b.id, { status: "escalated" });
      toast("팀장 개입을 요청했습니다.", "ok");
    });
    else next(c);
  };
  const labels = (c: DeckCard): [string, string] =>
    c.kind === "gate" ? ["보완 요청", "승인"] : c.kind === "bn" ? [c.b.status === "escalated" ? "다음" : "팀장 개입", "해소"] : ["다음", "과제 열기"];

  /** 단추와 밀기가 같은 길을 쓴다 */
  const decide = (c: DeckCard, dir: 1 | -1, from = 0) => {
    const run = () => { (dir > 0 ? right : left)(c); setX(0); };
    if (departs(c, dir)) leave(box.current, from, dir * window.innerWidth, at, run);
    else { if (from) settle(box.current, from, 0, at); run(); }
  };

  const onStart = (e: React.TouchEvent) => {
    const t = e.touches[0];
    if (startsAtEdge(t.clientX)) { start.current = null; return; }
    start.current = { x: t.clientX, y: t.clientY }; axis.current = null; vel.current.reset();
  };
  const onMove = (e: React.TouchEvent) => {
    if (!start.current) return;
    const t = e.touches[0];
    const dx = t.clientX - start.current.x, dy = t.clientY - start.current.y;
    if (!axis.current) axis.current = lockAxis(dx, dy);
    if (axis.current !== "x") return;
    const nx = dampen(dx, SWIPE_THRESHOLD * 1.4);
    vel.current.add(nx, e.timeStamp);
    setX(nx);
  };
  const back = (v: number) => { const from = x; setX(0); settle(box.current, from, v, at); };
  const onEnd = (e: React.TouchEvent) => {
    const v = vel.current.at(e.timeStamp);
    // 판단은 되돌릴 수 있어도 무게가 있다: 튕길 때도 문턱의 반은 밀어야 넘긴다
    const go = axis.current === "x" && (Math.abs(x) >= THROW || (Math.abs(x) >= THROW / 2 && isFlick(x, v)));
    start.current = null; axis.current = null;
    if (go && card) decide(card, x > 0 ? 1 : -1, x); else back(v);
  };

  const head = (c: DeckCard) => c.kind !== "bn" ? <PendingWord a={c.a} />
      : <Word tone={c.b.alert === "red" ? "danger" : "warn"} shape={c.b.alert === "red" ? "stop" : "warn"}>병목 {dayWord(c.b.d_label, true)}</Word>;

  return (
    <>
      {due.length > 0 && (
        <button type="button" onClick={() => { setSkipped([]); setOpen(true); }} className="btn-primary mt-3.5 min-h-[48px] w-full justify-center">
          <IconApprove className="h-5 w-5" aria-hidden /><span>오늘의 판단함 <span className="num">{due.length}</span>건 보기</span>
        </button>
      )}
      <MobileBottomSheet open={open} onClose={() => setOpen(false)} title="오늘의 판단함" snap={32.5}
        kicker={card ? <span className="num">{all.length - cards.length + 1} / {all.length}</span> : undefined}
        footer={card ? (
          <div className="grid grid-cols-2 gap-2">
            <button className="btn-ghost min-h-[52px] justify-center text-sm" onClick={() => decide(card, -1)}>{labels(card)[0]}</button>
            <button className="btn-primary min-h-[52px] justify-center text-sm" onClick={() => decide(card, 1)}>{labels(card)[1]}</button>
          </div>) : undefined}>
        {card ? (
          <div className="px-4 pb-4 pt-5">
            <div className="deck" data-behind={Math.min(2, cards.length - 1)}>
              <div key={card.key} ref={box} className="deck-card" style={{ transform: x ? at(x) : undefined, touchAction: "pan-y" }}
                onTouchStart={onStart} onTouchMove={onMove} onTouchEnd={onEnd} onTouchCancel={() => { start.current = null; axis.current = null; back(0); }}>
                <div className="flex min-h-[1.75rem] items-center justify-between gap-2">
                  {head(card)}
                  {x !== 0 && <span className="deck-act" data-armed={Math.abs(x) >= THROW || undefined} data-side={x > 0 ? "right" : "left"} style={{ opacity: Math.min(1, Math.abs(x) / THROW) }} aria-hidden>{labels(card)[x > 0 ? 1 : 0]}</span>}
                </div>
                <div className="mt-1 flex items-center gap-3">{card.kind !== "bn" && <ProjectThumb id={card.a.project_id} size={48} />}<p className="min-w-0 break-keep text-t2 text-fg-strong">{card.kind === "bn" ? card.b.title : card.a.project_name}</p>{card.kind === "gate" && <FxArt name="gate" className="fx-gate ml-auto" />}</div>
                {card.kind === "bn" ? (
                  <dl className="mt-3 grid grid-cols-[6.5rem_1fr] gap-y-1.5 text-t4-sub">
                    <dt className="text-fg-muted">과제</dt><dd className="min-w-0 text-fg"><ProjectTag id={card.b.project_id} name={card.b.project_name || "공통"} /></dd>
                    {card.b.counterparty && <><dt className="text-fg-muted">관련 부서·업체</dt><dd className="break-keep text-fg">{card.b.counterparty}</dd></>}
                    <dt className="text-fg-muted">해소 예정일</dt><dd className={`num ${card.b.overdue ? "font-semibold text-danger" : "text-fg"}`}>{card.b.expected_resolve_date || "미정"}{card.b.overdue ? " (초과)" : ""}</dd>
                    {card.b.impact_summary && <><dt className="text-fg-muted">영향</dt><dd className="break-keep text-fg">{card.b.impact_summary}</dd></>}
                  </dl>
                ) : (
                  <>
                    {pendingWhy(card.a) && <p className="mt-1 break-keep text-t4 text-fg-secondary">{pendingWhy(card.a)}</p>}
                    {card.a.issue && <p className="mt-2 break-keep text-t4-sub text-fg-muted">{clean(card.a.issue)}</p>}
                    <button type="button" className="btn-quiet -ml-2.5 mt-2 min-h-[44px]" onClick={() => openPending(card.a)}>과제 열어 자세히 보기</button>
                  </>
                )}
              </div>
            </div>
            <p className="mt-3 text-balance break-keep text-center text-t4-sub text-fg-muted">
              <span className="block">카드를 오른쪽으로 밀면 {labels(card)[1]}, 왼쪽으로 밀면 {labels(card)[0]}.</span> <span className="block">처리한 뒤 5초 안에 되돌릴 수 있습니다.</span></p>
          </div>
        ) : (
          <>
          {/* 4.55.0: 마지막 장을 처리하면 남은 장수 고리가 닫히고 처리한 건수를 보인다 */}
          {!due.length && handled > 0 && (
            <div className="pt-4 text-center" role="status">
              <svg className="deck-ring" viewBox="0 0 40 40" aria-hidden><circle className="bg" cx="20" cy="20" r="16" /><circle className="fg" cx="20" cy="20" r="16" pathLength={100} /><path d="M13 20.5l4.5 4.5L27 15.5" pathLength={20} /></svg>
              <p className="text-t3 font-semibold text-fg-strong num">오늘 {handled}건 처리</p>
            </div>
          )}
          <Empty art={due.length ? "pending" : "done"} title={due.length ? "끝까지 살펴봤습니다" : "오늘 판단할 일을 모두 마쳤습니다"}
            action={<div className="flex gap-2">
              {due.length > 0 && <button type="button" className="btn-ghost" onClick={() => setSkipped([])}>남은 {due.length}건 다시 보기</button>}
              <button type="button" className="btn-ghost" onClick={() => setOpen(false)}>닫기</button></div>}>
            {due.length ? "넘긴 카드는 판단하지 않은 채로 남아 있습니다." : "처리한 내용은 5초 안에 되돌릴 수 있습니다."}
          </Empty>
          </>
        )}
      </MobileBottomSheet>
      <ReviseSheet project={revise} onClose={() => setRevise(null)} nested toast={toast}
        onSent={() => { if (revise) setSkipped((s) => [...s, `approve:${revise.project_id}`]); reload(); }} />
    </>
  );
}
