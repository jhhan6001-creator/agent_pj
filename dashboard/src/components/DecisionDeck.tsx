// Platform 1.7.0 모바일 전용 「오늘의 판단함」 — 승인 대기 · 보완 필요 · 병목 확인 건을 한 장씩 넘기는 카드
//  - 엄지 영역 하단 버튼 [보완 요청]/[승인] (병목은 [팀장 개입]/[해소]) 또는 좌우 스와이프
//  - 되돌리기 어려운 처리는 5초 [실행 취소] 토스트 뒤에 서버에 확정 + 미세 진동(navigator.vibrate(10))
//  - 화면 끝 24px 에서 시작한 몸짓과 대각선 이동은 받지 않는다(iOS 뒤로가기 · 세로 스크롤 우선)
import { useMemo, useRef, useState } from "react";
import { ChevronRight, Inbox } from "lucide-react";
import { api, type BnList, type Bottleneck, type PendingAction } from "../api/client";
import { useAuth } from "../context/AuthContext";
import MobileBottomSheet, { MemoSheet } from "./MobileBottomSheet";
import { SWIPE_THRESHOLD, dampen, lockAxis, startsAtEdge, useUndo } from "./SwipeableRow";
import { StatusMark } from "./Glyphs";
import { ProjectTag, ProjectThumb } from "./ProjectThumb";
import { clean } from "./ui";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;
export type DeckCard =
  | { key: string; kind: "gate"; a: PendingAction }
  | { key: string; kind: "review"; a: PendingAction }
  | { key: string; kind: "bn"; b: Bottleneck };

/** 판단함 카드 순서: 팀장 승인 → 빨간 병목 → 보완 필요 → 그 밖의 병목(예정일 초과 · 경보만) — 순수 함수 */
export function deckCards(pending: PendingAction[], bn: Bottleneck[], canGate: boolean, canBn: boolean): DeckCard[] {
  const gates = pending.filter((a) => a.kind === "gate" && a.can_approve && canGate).map((a) => ({ key: `approve:${a.project_id}`, kind: "gate" as const, a }));
  const reviews = pending.filter((a) => a.kind !== "gate").map((a) => ({ key: `review:${a.project_id}`, kind: "review" as const, a }));
  const bns = canBn ? bn.filter((b) => b.alert || b.overdue) : [];
  const red = bns.filter((b) => b.alert === "red").map((b) => ({ key: `bn:${b.id}`, kind: "bn" as const, b }));
  const rest = bns.filter((b) => b.alert !== "red").map((b) => ({ key: `bn:${b.id}`, kind: "bn" as const, b }));
  return [...gates, ...red, ...reviews, ...rest];
}

const vibrate = () => { try { navigator.vibrate?.(10); } catch { /* 지원 안 함 */ } };

export default function DecisionDeck({ pending, bn, toast, onOpen, reload }: {
  pending: PendingAction[]; bn: BnList | null; toast: Toast; onOpen: (id: string) => void; reload: () => void;
}) {
  const { can } = useAuth();
  const undo = useUndo();
  const [open, setOpen] = useState(false);
  const [skipped, setSkipped] = useState<string[]>([]);
  const [revise, setRevise] = useState<PendingAction | null>(null);
  const [x, setX] = useState(0);
  const [anim, setAnim] = useState(false);
  const start = useRef<{ x: number; y: number } | null>(null);
  const axis = useRef<"x" | "y" | null>(null);

  const all = useMemo(() => deckCards(pending, bn?.items ?? [], can("approve_gates"), !!bn?.can_report), [pending, bn, can]);
  const cards = all.filter((c) => !undo.pending(c.key) && !skipped.includes(c.key));
  const card = cards[0];
  if (!all.length) return null;

  const next = (c: DeckCard) => setSkipped((s) => [...s, c.key]);
  const right = (c: DeckCard) => {
    vibrate();
    if (c.kind === "gate") undo.schedule(c.key, `'${c.a.project_name}' 승인`, async () => {
      const r = await api.approve(c.a.project_id);
      toast(`승인했습니다${r.slack_delivery?.status === "queued" ? " · Slack 스레드 알림을 보내는 중입니다" : ""}.`, "ok");
    });
    else if (c.kind === "bn") undo.schedule(c.key, `'${c.b.title}' 해소 처리`, async () => {
      await api.resolveBottleneck(c.b.id, "모바일 판단함에서 해소 처리");
      toast("병목을 해소 처리했습니다.", "ok");
    });
    else { setOpen(false); onOpen(c.a.project_id); }
  };
  const left = (c: DeckCard) => {
    vibrate();
    if (c.kind === "gate") setRevise(c.a);
    else if (c.kind === "bn" && c.b.status !== "escalated") undo.schedule(c.key, `'${c.b.title}' 팀장 개입 요청`, async () => {
      await api.updateBottleneck(c.b.id, { status: "escalated" });
      toast("팀장 개입을 요청했습니다.", "ok");
    });
    else next(c);
  };
  const labels = (c: DeckCard): [string, string] =>
    c.kind === "gate" ? ["보완 요청", "승인"] : c.kind === "bn" ? [c.b.status === "escalated" ? "다음" : "팀장 개입", "해소"] : ["다음", "과제 열기"];

  const onStart = (e: React.TouchEvent) => {
    const t = e.touches[0];
    if (startsAtEdge(t.clientX)) { start.current = null; return; }
    start.current = { x: t.clientX, y: t.clientY }; axis.current = null; setAnim(false);
  };
  const onMove = (e: React.TouchEvent) => {
    if (!start.current) return;
    const t = e.touches[0];
    const dx = t.clientX - start.current.x, dy = t.clientY - start.current.y;
    if (!axis.current) axis.current = lockAxis(dx, dy);
    if (axis.current === "x") setX(dampen(dx, SWIPE_THRESHOLD * 1.4));
  };
  const onEnd = () => {
    const dx = x;
    start.current = null; setAnim(true); setX(0);
    if (axis.current === "x" && card && Math.abs(dx) >= SWIPE_THRESHOLD * 1.2) (dx > 0 ? right : left)(card);
    axis.current = null;
  };

  const head = (c: DeckCard) => c.kind === "gate"
    ? <><StatusMark shape="stop" className="text-danger" />팀장 승인 대기</>
    : c.kind === "review" ? <><StatusMark shape="warn" className="text-warn-icon" />보완 필요 · 확인</>
      : <><StatusMark shape={c.b.alert === "red" ? "stop" : "warn"} className={c.b.alert === "red" ? "text-danger" : "text-warn-icon"} />병목 확인 · {c.b.d_label}</>;

  return (
    <>
      <button onClick={() => { setSkipped([]); setOpen(true); }}
        className="flex min-h-[48px] w-full items-center gap-3 border-b border-line px-4 text-left active:bg-surface-press">
        <Inbox className="h-5 w-5 shrink-0 text-fg-secondary" />
        <span className="min-w-0 flex-1"><span className="block text-base font-semibold text-fg-strong">오늘의 판단함</span>
          <span className="block truncate text-xs text-fg-muted">한 장씩 넘기며 승인 · 보완 요청 · 병목 확인</span></span>
        <span className="mono text-lg font-semibold tabular-nums text-fg-strong">{cards.length}</span>
        <ChevronRight className="h-4 w-4 shrink-0 text-fg-muted" />
      </button>
      <MobileBottomSheet open={open} onClose={() => setOpen(false)} title="오늘의 판단함" snap
        kicker={card ? <span className="mono">{all.length - cards.length + 1} / {all.length}</span> : undefined}
        footer={card ? (
          <div className="grid grid-cols-2 gap-2">
            <button className="btn-ghost min-h-[52px] justify-center text-base" onClick={() => left(card)}>{labels(card)[0]}</button>
            <button className="btn-primary min-h-[52px] justify-center text-base" onClick={() => right(card)}>{labels(card)[1]}</button>
          </div>) : undefined}>
        {card ? (
          <div className="px-4 py-4">
            <div className={`relative border border-line-strong bg-canvas ${anim ? "transition-transform duration-tab" : ""}`}
              style={{ transform: `translate3d(${x}px,0,0) rotate(${x / 40}deg)`, touchAction: "pan-y" }}
              onTouchStart={onStart} onTouchMove={onMove} onTouchEnd={onEnd} onTouchCancel={() => { start.current = null; setAnim(true); setX(0); }}>
              <div className="flex items-center gap-2 border-b border-line px-4 py-2.5 text-sm text-fg-secondary">{head(card)}</div>
              <div className="space-y-2 px-4 py-4">
                <div className="flex items-center gap-3 text-lg font-semibold leading-snug text-fg-strong">
                  {card.kind !== "bn" && <ProjectThumb id={card.a.project_id} size={48} />}
                  <span className="min-w-0 break-keep">{card.kind === "bn" ? card.b.title : card.a.project_name}</span></div>
                {card.kind === "bn" ? (
                  <dl className="grid grid-cols-[6.5rem_1fr] gap-y-1.5 text-sm">
                    <dt className="text-fg-muted">과제</dt><dd className="text-fg"><ProjectTag id={card.b.project_id} name={card.b.project_name || "-"} /></dd>
                    <dt className="text-fg-muted">관련 부서·업체</dt><dd className="text-fg">{card.b.counterparty || "-"}</dd>
                    <dt className="text-fg-muted">해소 예정일</dt><dd className={`mono ${card.b.overdue ? "text-danger" : "text-fg"}`}>{card.b.expected_resolve_date || "미정"}{card.b.overdue ? " (초과)" : ""}</dd>
                    <dt className="text-fg-muted">영향</dt><dd className="text-fg">{card.b.impact_summary || "-"}</dd>
                  </dl>
                ) : (
                  <>
                    <div className="text-sm text-fg-secondary">{card.a.label}</div>
                    {card.a.issue && <div className="text-sm leading-relaxed text-fg-muted">{clean(card.a.issue)}</div>}
                    <button className="text-sm text-fg-secondary underline-offset-2 hover:underline" onClick={() => { setOpen(false); onOpen(card.a.project_id); }}>과제 상세 열기</button>
                  </>
                )}
              </div>
              {x !== 0 && <div className={`pointer-events-none absolute inset-x-0 top-0 h-0.5 ${x > 0 ? "bg-brand" : "bg-warn-led"}`} />}
            </div>
            <p className="mt-3 text-center text-xs text-fg-muted">오른쪽으로 밀면 {labels(card)[1]}, 왼쪽으로 밀면 {labels(card)[0]}. 처리 후 5초 안에 되돌릴 수 있습니다.</p>
            {cards.length > 1 && <p className="mt-1 text-center text-xs text-fg-subtle">다음 {cards.length - 1}건 대기</p>}
          </div>
        ) : (
          <div className="px-4 py-10 text-center text-sm text-fg-muted">오늘 판단할 건을 모두 처리했습니다.</div>
        )}
      </MobileBottomSheet>
      <MemoSheet open={!!revise} onClose={() => setRevise(null)} nested title="보완 요청" kicker={revise?.project_name}
        placeholder="무엇을 보완해야 하는지 적어 주세요 (AI가 이 메모로 다시 작성합니다)" submitLabel="보완 요청 보내기"
        onSubmit={async (text) => {
          if (!revise) return;
          try { await api.revise(revise.project_id, text); toast("보완 요청을 보냈습니다.", "ok"); setSkipped((s) => [...s, `approve:${revise.project_id}`]); setRevise(null); reload(); }
          catch (e: any) { toast(e.message, "err"); }
        }} />
    </>
  );
}
