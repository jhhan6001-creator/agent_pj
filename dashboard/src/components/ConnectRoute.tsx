// Platform 4.30.0 · 연결 길 (ADR 050): 내 요청이 지나는 순서를 위에서 아래로 한 줄에 놓는다. 내 PC → 1순위 → 2순위 → 3순위.
//  · 불이 켜진 자리가 다음 요청을 맡는 구독이다. 순위만 보지 않고 실제로 로그인되어 쓸 수 있는 것만 켜진다(lib/connectView.ts)
//  · 모든 자리는 같은 줄 모양이다: 표식 · 이름 → 남은 한도 → 상태 한 마디 → 동작. 설정과 로그인 단계는 그 자리에서 펼친다
import type { CSSProperties, HTMLAttributes, ReactNode } from "react";
import { ChevronDown } from "lucide-react";
import { fmtNear, type ConnectStatus, type LocalProvider } from "../api/client";
import { loggedInOn, readyDevice, SUB_NAME, usableProviders, type StopState, type UsageLimit } from "../lib/connectView";
import { glue } from "../lib/text";
import type { MarkShape } from "./Glyphs";
import { Fold } from "./motion";
import { Dots, Word, type WordTone } from "./ui";

export const STOP_WORD: Record<StopState, { tone: WordTone; shape: MarkShape; dot?: string }> = {
  done: { tone: "accent", shape: "ok", dot: "on" }, busy: { tone: "run", shape: "run", dot: "run" },
  warn: { tone: "warn", shape: "warn", dot: "warn" }, fail: { tone: "danger", shape: "stop", dot: "danger" }, off: { tone: "muted", shape: "idle" },
};

/** 다음 요청이 어디로 가는지 한 문장. brief 는 바로 아래에 길이 보일 때다: PC · 다음 순위 · 할 일은 그 줄이 말한다 */
export function RouteNow({ pc, order, mobile, brief = false }: { pc: ConnectStatus; order: LocalProvider[]; mobile: boolean; brief?: boolean }) {
  const device = readyDevice(pc);
  const [first, second] = usableProviders(pc, device, order);
  if (first && brief) return <>다음 요청은 <b>{SUB_NAME[first]}</b>가 맡습니다.</>;
  if (first) return <Dots items={[<>AX 작업은 지금 <b>{SUB_NAME[first]}</b>로 실행됩니다</>, `내 PC ${device!.hostname}`, second && `다음: ${SUB_NAME[second]}`]} />;
  if (!device) return <>지금 응답할 수 있는 내 PC가 없습니다.{!brief && " 내 PC를 연결하거나 켜면 실제 실행 경로가 여기에 표시됩니다."}</>;
  if (order.some((p) => loggedInOn(pc, device, p))) return <>PC에는 로그인되어 있지만 AX 작업에 아직 쓰지 않습니다. {mobile ? "PC 화면에서 쓸 구독의 사용을 켜세요." : "쓸 구독의 줄에서 사용을 켜세요."}</>;
  return <>내 PC는 준비되었습니다. {brief ? "아직 연결된 구독이 없습니다." : "구독을 하나 이상 연결하면 실제 실행 경로가 여기에 표시됩니다."}</>;
}

export function RouteStop({ id, lead = false, onPath = false, mark, name, rank, sub, state, word, meters, actions, toggle, handle, children, ...drag }: {
  id: string;
  /** 다음 요청을 맡는 자리 · 거기까지 지나는 자리 */ lead?: boolean; onPath?: boolean;
  mark: ReactNode; name: string; rank?: string; sub?: ReactNode; state: StopState; word: string;
  meters?: ReactNode; actions?: ReactNode; toggle?: { text: string; open: boolean; onToggle: () => void };
  /** 순서를 바꾸는 동안의 끌기 손잡이 */ handle?: ReactNode; children?: ReactNode;
} & Pick<HTMLAttributes<HTMLLIElement>, "onDragOver" | "onDrop">) {
  const s = STOP_WORD[state];
  return (
    <li className="stop" data-lead={lead || undefined} data-path={onPath || undefined} data-flip={id} {...drag}>
      <span className="trail-dot" data-tone={s.dot} aria-hidden />
      <div className="trail-row">
        <div className="route-row">
          <span className="route-mark">{handle ?? mark}</span>
          <div className="route-name">
            <h3>{name}{rank && <span className="num">{rank}</span>}</h3>
            {sub && <p>{typeof sub === "string" ? glue(sub) : sub}</p>}
          </div>
          {meters && <div className="route-meters">{meters}</div>}
          <Word tone={s.tone} shape={s.shape} className="route-state">{word}</Word>
          {actions && <div className="route-act">{actions}</div>}
          {toggle && (
            <button type="button" className="btn-quiet touch route-more" aria-expanded={toggle.open} aria-controls={`${id}-body`} aria-label={`${name} ${toggle.text} ${toggle.open ? "접기" : "펼치기"}`} onClick={toggle.onToggle}>
              <span>{toggle.text}</span><ChevronDown className={`disclose-chevron h-4 w-4 ${toggle.open ? "rotate-180" : ""}`} aria-hidden />
            </button>
          )}
        </div>
        {children && <Fold open={!!toggle?.open} id={`${id}-body`}><div className="route-body">{children}</div></Fold>}
      </div>
    </li>
  );
}

/** 남은 한도: 5시간 · 주간. 막대는 남은 만큼이다. 얼마 남지 않았을 때만 초기화 시각이 줄에 나타나고, 평소에는 펼친 자리에서 본다 */
export function LimitMeters({ limits }: { limits: UsageLimit[] }) {
  return (
    <dl className="limits">
      {limits.map((u) => {
        const low = u.left !== null && u.left <= 10;
        return (
          <div key={u.key} data-low={low || undefined} title={u.resetAt ? `${fmtNear(u.resetAt)} 초기화` : undefined}>
            <dt>{u.name}</dt>
            <dd className="num">{u.left === null ? "갱신 필요" : <><b>{u.left}%</b> 남음</>}</dd>
            <i aria-hidden style={{ "--v": (u.left ?? 0) / 100 } as CSSProperties} />
            {low && u.resetAt && <dd className="limit-reset num">{fmtNear(u.resetAt)} 초기화</dd>}
          </div>
        );
      })}
    </dl>
  );
}
