// Platform 4.19.0 · 새 첫 화면 배치 「지금 할 일」 (계획안 4.1)
//  · 할 일을 명령 입력보다 먼저, 한 번씩만 보여 준다. 첫 행에만 채운 단추 하나를 둔다
//  · 읽는 중에 새 소식이 와도 행을 옮기지 않는다. 「변경 n건 반영」을 눌러야 순서가 바뀐다
//  · 본문 안쪽이 960px 이상일 때만 두 열(65:35). AI 작업함은 확인할 결과 · 실패가 있으면 오른쪽 맨 위
//  4.30.0 (ADR 050): 할 일은 위에서 아래로 한 줄의 길이다. 광점은 첫 일에만 놓이고, 처리하면 다음 일이 그 자리로 올라온다(useFlip).
//    종류는 바탕 없는 글자로, 두 번째 줄부터의 단추는 조용하게. 휴대폰은 줄 전체를 눌러 연다
//  4.47.0 (모바일 UI/UX 검토 1단계): 휴대폰의 두 번째 줄부터는 밀어서 처리한다. 오른쪽 = 이 줄의 기본 동작(누르기와 같음),
//    왼쪽 = 브리핑은 「오늘 숨김」, 할 일은 「내일 다시」(이 기기에서만 다음 날까지 내려 둔다, lib/deskSnooze.ts). 같은 동작은 펼친 단추에도 있다
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Check, ChevronDown, ChevronRight, Loader2 } from "lucide-react";
import { IconNext } from "./icons/AxIcons";
import { type BriefItem, type DeskAction, type DeskFocusCard, type MorningDesk as Desk } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { useBgJobs } from "../lib/bgJobs";
import { briefParts, deskTitle, deskWhy, DESK_ICON, deskState, handoffTarget, overdueLabel } from "../lib/deskKinds";
import { gateAct, gateLead } from "../lib/gate";
import { DESK_GROUP, deskGroup, deskRows, rowChanges, type DeskRow } from "../lib/deskRows";
import { jobsToCheck, useJobsSeen } from "../lib/jobsSeen";
import { useFlip } from "../lib/flip";
import { Fold } from "./motion";
import { NotFresh } from "./LoadState";
import { revealElement } from "../lib/motion";
import CollabCard from "./CollabCard";
import { ProjectTagFor } from "./ProjectThumb";
import { Word } from "./ui";
import { taskIcon } from "../lib/workIcons";
import SwipeableRow, { useUndo } from "./SwipeableRow";
import { snoozeRow, snoozedIds } from "../lib/deskSnooze";

type Tone = "info" | "ok" | "err";

const OPEN_LABEL: Record<string, string> = { urgent: "긴급업무 열기", collab_ask: "요청 확인하기", collab: "협업 내용 보기" };
const BRIEF_LABEL: Record<string, string> = { risk: "과제 계획 보기", revision: "바뀐 문서 보기", upcoming: "일정 확인하기" };

/** 이 탭에서 데스크를 한 번이라도 그렸는가(차례 등장은 처음 한 번만) */
let deskEntered = false;

export default function DeskNow({ desk, err, mobile, me, armed, busy, running, onRun, onDisarm, onPlan, onBrief, reload, toast, onProjects, command, drafts, gps, tray, weekly, schedule }: {
  desk: Desk; /** 새로 읽지 못한 까닭 */ err: string; mobile: boolean; me: string; armed: string; busy: string; running: number;
  onRun: (c: DeskFocusCard, a: DeskAction) => void; onDisarm: () => void; onPlan: (pid: string) => void;
  onBrief: (b: BriefItem, outcome: "executed" | "dismissed") => void; reload: () => void;
  toast: (t: string, tone?: Tone) => void; onProjects?: () => void;
  command: ReactNode; drafts: ReactNode; gps: ReactNode; tray: ReactNode;
  /** 4.69.0: 오른쪽 열 맨 위의 「일정」 판(축약 달력) */ schedule?: ReactNode;
  /** Engine 4.13.0: 주간보고 초안 카드 (「지금 할 일」 위) */ weekly?: ReactNode;
}) {
  const { can } = useAuth();
  const canApprove = can("approve_gates");
  const undo = useUndo();
  const [snoozeVer, setSnoozeVer] = useState(0);
  const latest = useMemo(() => {
    const all = deskRows(desk, canApprove);
    if (!mobile) return all;
    const off = snoozedIds();
    const rows = all.rows.filter((r) => !off.has(r.id));
    return { ...all, rows, total: all.total - (all.rows.length - rows.length) };
  }, [desk, canApprove, mobile, snoozeVer]); // eslint-disable-line react-hooks/exhaustive-deps
  const [held, setHeld] = useState(latest);
  const mine = useRef(false); // 내가 누른 처리 뒤의 갱신은 바로 반영한다
  const changes = rowChanges(held.rows.map((r) => r.id), latest.rows.map((r) => r.id));
  const flip = useFlip<HTMLDivElement>();
  // 4.50.0: 이 탭에서 처음 그릴 때만 줄이 40ms 간격으로 차례로 들어온다(다시 열거나 새로 읽을 때는 그대로 둔다)
  const [entering, setEntering] = useState(() => !deskEntered);
  useEffect(() => { deskEntered = true; const t = window.setTimeout(() => setEntering(false), 900); return () => window.clearTimeout(t); }, []);
  useEffect(() => {
    if (changes && mine.current) flip.capture(); // 처리한 줄이 빠지면 다음 일이 그 자리로 올라온다
    if (!changes || mine.current || document.hidden || !held.rows.length) { mine.current = false; setHeld(latest); }
  }, [latest]); // eslint-disable-line react-hooks/exhaustive-deps
  // 같은 목록이면 내용(기한 · 상태)은 제자리에서 새 값으로 그린다
  const shownSet = changes ? held : latest;
  // 「내일 다시」를 기다리는 줄(5초 실행 취소)은 바로 빠지고 다음 일이 올라온다
  const rows = shownSet.rows.filter((r) => !undo.pending(`snooze:${r.id}`));
  const total = shownSet.total - (shownSet.rows.length - rows.length);
  // 4.50.0: 이 화면을 보는 동안 할 일을 모두 끝낸 순간에만 완료 표시를 그린다(처음부터 빈 날은 평소 문구)
  const hadWork = useRef(false);
  if (rows.length) hadWork.current = true;
  const cleared = rows.length === 0 && hadWork.current;
  const snooze = (id: string, title: string) => {
    mine.current = true;
    undo.schedule(`snooze:${id}`, `'${title}' 내일 다시`, () => { snoozeRow(id); setSnoozeVer((v) => v + 1); });
  };

  const waiting = desk.collab_waiting ?? [];
  const groups = (["answer", "work"] as const).map((id) => ({ id, rows: rows.map((r, i) => ({ r, i })).filter((x) => deskGroup(x.r, canApprove) === id) }))
    .filter((g) => g.rows.length);

  // 작업함 자리는 화면에 들어온 시점에 정한다(보는 중에 과제 카드가 밀리지 않게)
  const jobs = useBgJobs();
  const toCheck = jobsToCheck(jobs, useJobsSeen());
  const [trayFirst, setTrayFirst] = useState(toCheck > 0);
  const settled = useRef(false);
  useEffect(() => { if (!settled.current && jobs.length) { settled.current = true; setTrayFirst(toCheck > 0); } }, [jobs, toCheck]);

  const refresh = () => { flip.capture(); setHeld(latest); setTrayFirst(toCheck > 0); };
  const gpsRef = useRef<HTMLDivElement>(null);
  const Title = mobile ? "h1" : "h2"; // PC 는 화면 제목(현황 홈)이 h1

  const now = (
    <section className={`panel light-studio ${mobile ? "p-4" : "px-5 pb-4"}`} data-desk="now" aria-labelledby="desk-now-h">
      {/* 4.51.0: PC 머리줄은 오른쪽 판의 .sec-h 와 같은 높이(3.6rem) · 굵기로, 두 줄의 제목과 밑줄이 한 높이에 선다 */}
      <div className={`flex flex-wrap items-center gap-x-3 gap-y-1 ${mobile ? "min-h-[36px]" : "min-h-[3.6rem]"}`}>
        <Title id="desk-now-h" className="text-t2 font-bold text-fg-strong">{rows.length ? <>지금 할 일 <span className="num">{total}</span>건</> : "지금 할 일"}</Title>
        {total > rows.length && <span className="text-t5 text-fg-muted">먼저 볼 {rows.length}건</span>}
        {(err || changes > 0) && <div className="sec-acts"><NotFresh lost={err} />
          {changes > 0 && <button type="button" className="btn-ghost" onClick={refresh}>변경 <span className="num">{changes}</span>건 반영</button>}</div>}
      </div>
      <span className="light-beam-rule" data-tone={groups[0]?.id === "answer" ? "danger" : running > 0 ? "run" : undefined} aria-hidden="true" />
      {rows.length === 0 ? (
        <div className="py-4" data-desk="now-empty" data-cleared={cleared || undefined}>
          {cleared && <svg viewBox="0 0 40 40" className="desk-cleared" aria-hidden><circle cx="20" cy="20" r="17" pathLength={1} /><path d="M12.5 20.5l5 5 10-11" pathLength={1} /></svg>}
          <p className="text-t3 text-fg-strong">{cleared ? "지금 맡은 일을 모두 마쳤습니다" : "지금 맡은 일이 없습니다"}</p>
          <p className="mt-1 text-sm text-fg-muted">담당 단계나 협조 요청이 생기면 여기에 먼저 보입니다.</p>
          {(onProjects || gps) && (
            <button type="button" className="btn-primary mt-3"
              onClick={() => (onProjects ? onProjects() : revealElement(gpsRef.current, "start"))}>참여 과제 보기</button>
          )}
        </div>
      ) : (
        <div className="trail" ref={flip.ref} data-enter={entering || undefined}>
          {groups.map((g) => (
            <section key={g.id} aria-labelledby={`desk-g-${g.id}`} data-desk-group={g.id}>
              <h3 id={`desk-g-${g.id}`}>{DESK_GROUP[g.id]} <span className="num">{g.rows.length}</span></h3>
              <ol>
          {g.rows.map(({ r, i }) => r.type === "collab" ? (
            <CollabCard key={r.id} c={r.c} me={me} showProject trail quiet={i > 0} onOpenProject={() => onPlan(r.c.project_id)}
              onChanged={() => { mine.current = true; reload(); }} toast={toast} />
          ) : (
            <Row key={r.id} r={r} lead={i === 0} mobile={mobile} armed={armed === r.id} busy={busy === r.id} onDisarm={onDisarm} onPlan={onPlan}
              onSnooze={mobile && i > 0 && g.id === "work" && r.type === "focus" && r.f.kind !== "gate" ? () => snooze(r.id, deskTitle(r.f.title)) : undefined}
              onRun={(a) => { if (r.type !== "focus") return; mine.current = a.kind === "handoff"; onRun(r.f, a); }}
              onBrief={(o) => { if (r.type !== "brief") return; mine.current = o === "dismissed"; onBrief(r.b, o); }} />
          ))}
              </ol>
            </section>
          ))}
        </div>
      )}
      {waiting.length > 0 && (
        <section className="mt-1 border-t border-line" aria-labelledby="desk-g-wait" data-desk-group="wait">
          <h3 id="desk-g-wait" className="pt-3 text-t5 font-semibold text-fg-muted">{DESK_GROUP.wait} <span className="num">{waiting.length}</span></h3>
          <ul className="divide-y divide-line">
            {waiting.map((c) => (
              <li key={c.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2.5 text-sm">
                <span className="min-w-0 flex-1 basis-56">
                  <span className="block truncate font-semibold text-fg-strong">{c.title}</span>
                  <span className="block break-keep text-t4-sub text-fg-muted">{c.project_name} · {c.turn_text}</span>
                </span>
                <button type="button" className="btn-quiet -mr-2 shrink-0" aria-label={`협업 내용 보기: ${c.title}`} onClick={() => onPlan(c.project_id)}>협업 내용 보기</button>
              </li>
            ))}
          </ul>
        </section>
      )}
      {command}
      {drafts && <div className="mt-3">{drafts}</div>}
    </section>
  );
  const gpsBox = gps && <div ref={gpsRef}>{gps}</div>;
  const side = <>{schedule}{trayFirst ? <>{tray}{gpsBox}</> : <>{gpsBox}{tray}</>}</>;
  // 4.52.0: PC 에서 오른쪽 열이 화면보다 짧으면 내려 읽는 동안 위에 붙어 있게 한다(긴 「지금 할 일」 옆의 빈 자리를 없앤다)
  const sideRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = sideRef.current; if (!el || mobile) return;
    const fit = () => el.toggleAttribute("data-stick", el.offsetHeight + 48 < window.innerHeight);
    fit();
    const ro = new ResizeObserver(fit); ro.observe(el); window.addEventListener("resize", fit);
    return () => { ro.disconnect(); window.removeEventListener("resize", fit); };
  }, [mobile, !!gps, !!tray, !!schedule]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <section aria-label="내 업무 데스크" className="desk-next" data-running={running || undefined}>
      <div className="desk-next-cols" data-single={!gps && !tray && !schedule ? "" : undefined}>
        <div className="min-w-0">{weekly && <div className="mb-6 max-md:mb-4">{weekly}</div>}{now}</div>
        {(gps || tray || schedule) && <div ref={sideRef} className="desk-side min-w-0 space-y-6 max-md:space-y-4">{side}</div>}
      </div>
    </section>
  );
}

function Row({ r, lead, mobile, armed, busy, onRun, onBrief, onPlan, onDisarm, onSnooze }: {
  r: Exclude<DeskRow, { type: "collab" }>; lead: boolean; mobile: boolean; armed: boolean; busy: boolean;
  onRun: (a: DeskAction) => void; onBrief: (o: "executed" | "dismissed") => void; onPlan: (pid: string) => void; onDisarm: () => void;
  /** 휴대폰 · 두 번째 줄부터의 할 일: 「내일 다시」 */ onSnooze?: () => void;
}) {
  const [more, setMore] = useState(false);
  const f = r.type === "focus" ? r.f : null;
  const b = r.type === "brief" ? r.b : null;
  const pid = f?.project_id || b?.project_id || "";
  // 할 일은 기한과 이유가 따로 오고, 브리핑은 「지연 D+2 · 이유」 한 줄로 온다. 두 가지를 같은 자리에 같은 말로 놓는다. 마감이 지난 날만 붉다
  const { day, why } = f ? { day: f.d_label, why: deskWhy(f.why) } : briefParts(b?.reason);
  const kind = f?.kind ?? b?.kind ?? "", gate = f ? f.ref?.gate_kind : b?.gate_kind, k = deskState(kind, day, f ? f.ref?.alert : b?.alert, gate);
  const due = k.day || (f && !day && kind !== "gate" ? "기한 미정" : "");
  const common = !!f && !pid && f.kind !== "urgent"; // 과제에 속하지 않은 공통 일정
  const openAct = f?.actions.find((a) => a.kind === "open");
  const rest = (f?.actions ?? []).filter((a) => a.kind !== "open" && a.kind !== "handoff");
  const handoff = f?.actions.find((a) => a.kind === "handoff");
  const label = common ? "일정 보기" : kind === "gate" ? gateAct(gate, !lead) : f ? OPEN_LABEL[f.kind] ?? openAct?.label ?? "과제 계획 보기" : BRIEF_LABEL[b!.kind] ?? "열기";
  const go = () => {
    if (b) onBrief("executed");
    else if (common) location.hash = "calendar";
    else if (openAct || !pid) onRun(openAct ?? { kind: "open", label, prompt: "" });
    else onPlan(pid);
  };
  const extra = rest.length > 0 || !!handoff || !!b || !!onSnooze;
  const title = deskTitle(f?.title ?? b?.title);
  const home = kind === "urgent" ? "" : f?.project_name || b?.project_name || "공통"; // 제목이 과제명으로 시작하면 위 줄에는 그림만 두고, 긴급업무는 종류가 곧 소속이다
  const text = (
    <>
      <span className="flex min-w-0 items-center gap-2 text-t5 text-fg-muted">
        <Word tone={k.tone}>{k.label}</Word>
        <ProjectTagFor id={pid} name={home} title={title} />
        {due && <span className={`num shrink-0 ${kind !== "bottleneck" && overdueLabel(day) ? "font-semibold text-danger" : ""}`}>{due}</span>}
      </span>
      <span className="trail-title mt-0.5 line-clamp-2 break-keep">{title}</span>
      {why && <span className={`mt-0.5 break-keep text-t4-sub text-fg-muted ${lead || mobile ? "line-clamp-2" : "line-clamp-1"}`}>{why}</span>}
    </>
  );
  const toggle = extra && (
    <button type="button" className="press inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-lg text-fg-muted hover:bg-surface-hover pointer-coarse-44" aria-expanded={more}
      aria-label={`다른 작업: ${title}`} onClick={() => setMore((v) => !v)}>
      <ChevronDown className={`h-4 w-4 transition-transform duration-hover ${more ? "rotate-180" : ""}`} aria-hidden />
    </button>
  );
  const work = (
    <>
      {f?.handoff && (
        <p className="mt-1.5 flex max-w-full items-start gap-1.5 text-t4-sub text-fg-secondary" data-handoff>
          <IconNext className="mt-0.5 h-4 w-4 shrink-0 text-accent-icon" aria-hidden />
          <span className="min-w-0 break-keep"><span className="text-fg-muted">{f.kind === "gate" ? gateLead(gate) : "완료 시"}</span> {handoffTarget(f.handoff.text)}</span>
        </p>
      )}
      {(lead || extra) && (
        <div className="mt-3 flex flex-wrap items-center gap-2">
          {lead && <button type="button" className="btn-primary" onClick={go}>{label}</button>}
          {rest.map((a) => {
            const Icon = DESK_ICON[a.kind] ?? taskIcon(a.kind);
            return <button key={a.kind + a.label} type="button" className="btn-ghost" onClick={() => onRun(a)} title="코파일럿에 맡기기"><Icon className="h-4 w-4" aria-hidden />{a.label}</button>;
          })}
          {b && <button type="button" className="btn-ghost" aria-label={`오늘 숨김: ${b.title}`} onClick={() => onBrief("dismissed")}>오늘 숨김</button>}
          {onSnooze && <button type="button" className="btn-ghost" aria-label={`내일 다시: ${title}`} onClick={onSnooze}>내일 다시</button>}
          {handoff && (
            <button type="button" disabled={busy} onClick={() => onRun(handoff)} onBlur={() => { if (armed) onDisarm(); }} data-armed={armed || undefined}
              className={`btn-ghost ${armed ? "border-accent-line text-accent-strong" : ""}`}>
              {busy ? <Loader2 className="h-4 w-4 animate-spin motion-reduce:animate-none" aria-hidden /> : <Check className="h-4 w-4" aria-hidden />}
              {armed ? "한 번 더 누르면 전환합니다" : handoff.label}
            </button>
          )}
        </div>
      )}
    </>
  );
  const head = (
      <div className="flex items-center gap-x-3">
        {!lead && mobile
          ? <button type="button" className="min-w-0 flex-1 text-left" onClick={go}>{text}<span className="sr-only">, {label}</span></button>
          : <div className="min-w-0 flex-1">{text}</div>}
        {!lead && (mobile ? toggle || <ChevronRight className="mr-3 h-4 w-4 shrink-0 text-fg-subtle" aria-hidden /> : (
          <div className="flex shrink-0 items-center">
            <button type="button" className="btn-quiet" onClick={go} aria-label={`${label}: ${title}`}>{label}</button>
            {toggle || <span className="w-9" />}
          </div>
        ))}
      </div>
  );
  const swipe = mobile && !lead; // 첫 줄은 채운 단추로 처리한다
  return (
    <li className="stop" data-hl={r.id} data-flip={r.id} data-lead={lead || undefined}>
      <span className="trail-dot" data-tone={k.tone} aria-hidden />
      <div className="trail-row">
      {swipe ? (
        <SwipeableRow menu={false}
          onRight={{ label, icon: IconNext, run: go }}
          onLeft={b ? { label: "오늘 숨김", exits: true, run: () => onBrief("dismissed") } : onSnooze ? { label: "내일 다시", exits: true, run: onSnooze } : undefined}>
          {head}
        </SwipeableRow>
      ) : head}
      {lead ? work : extra && <Fold open={more}>{work}</Fold>}
      </div>
    </li>
  );
}
