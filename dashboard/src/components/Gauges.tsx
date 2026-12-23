// Platform 4.30.0 · 관제 계기 (ADR 050): 크기를 견주는 그림은 모두 가로 막대 한 가지로 그린다. 도넛 · 고리 · 상자 묶음을 대신한다.
//  · Bars   차례 막대(비용 · 문서 수): 가득 찬 끝이 없으므로 홈도 없다. 같은 판의 묶음은 같은 max 로 재서 길이를 서로 견준다
//  · Scale  0~100% 막대(활용률): 모든 줄이 같은 자 하나를 쓴다. 낮은 줄에만 호박 ▲ 와 「낮음」 이 붙는다
//  · Split  한 줄을 몫대로 나눈 막대(분담 · 저장소): 아래 범례가 곧 숫자표라 색만으로 읽지 않는다
//  · Gauge  정해진 끝까지 얼마나 왔나(예산 · 점수): 기준이 되는 자리에 눈금 하나, 이름은 눈금 왼쪽에 붙어 끝 값과 부딪치지 않는다
import type { CSSProperties, ReactNode } from "react";
import { Word } from "./ui";

const v = (ratio: number) => ({ "--v": Math.max(0, Math.min(1, ratio)) }) as CSSProperties;

export interface BarItem { key: string; name: ReactNode; value: number; text: ReactNode; note?: ReactNode; /** 있으면 줄 전체가 고르는 단추가 된다 */ onPick?: () => void; on?: boolean }
export function Bars({ items, max, label }: { items: BarItem[]; /** 옆 묶음과 견줄 때 같은 값을 넘긴다 */ max?: number; label: string }) {
  const top = Math.max(max ?? 0, ...items.map((i) => i.value)) || 1;
  return (
    <ol className="bars" aria-label={label}>
      {items.map((it) => {
        const row = (
          <>
            <span className="bar-name">{it.name}</span><b className="bar-text num">{it.text}</b>
            <span className="bar" aria-hidden>{it.value > 0 && <i style={v(it.value / top)} />}</span><span className="bar-note num">{it.note}</span>
          </>
        );
        return <li key={it.key}>{it.onPick ? <button type="button" className="bar-row" aria-pressed={!!it.on} onClick={it.onPick}>{row}</button> : <div className="bar-row">{row}</div>}</li>;
      })}
    </ol>
  );
}

export interface ScaleItem { key: string; name: string; pct: number; low?: boolean; /** 「12 / 15」처럼 비율 대신 적을 값 */ text?: string }
export function Scale({ items, label }: { items: ScaleItem[]; label: string }) {
  return (
    <div className="scale">
      <ul aria-label={label}>
        {items.map((it) => (
          <li key={it.key} data-low={it.low || undefined}>
            <span className="scale-name">{it.name}</span>
            <span className="scale-bar" aria-hidden>{it.pct > 0 && <i style={v(it.pct / 100)} />}</span>
            <span className="scale-text"><b className="num">{it.text ?? `${it.pct}%`}</b>{it.low && <Word tone="warn" shape="warn">낮음</Word>}</span>
          </li>
        ))}
      </ul>
      <div className="scale-axis num" aria-hidden><span>0</span><span>50</span><span>100%</span></div>
    </div>
  );
}

export interface SplitPart { key: string; name: string; value: number; text: ReactNode; color: string }
export function Split({ parts, label }: { parts: SplitPart[]; label: string }) {
  const total = parts.reduce((a, p) => a + p.value, 0);
  return (
    <div className="split">
      <div className="split-bar" role="img" aria-label={`${label}: ${parts.map((p) => `${p.name} ${total ? Math.round((p.value / total) * 100) : 0}%`).join(", ")}`}>
        {parts.map((p) => p.value > 0 && <i key={p.key} style={{ flexGrow: p.value, backgroundColor: p.color }} />)}
      </div>
      <dl>
        {parts.map((p) => (
          <div key={p.key}><dt><i className="key" style={{ backgroundColor: p.color }} aria-hidden />{p.name}</dt><dd className="num">{p.text}</dd></div>
        ))}
      </dl>
    </div>
  );
}

export function Gauge({ value, max = 100, mark, start, markText, end, tone, label }: {
  value: number; max?: number; /** 기준 자리 */ mark: number; start?: ReactNode; markText: ReactNode; end: ReactNode; tone?: "warn" | "danger"; label: string;
}) {
  const at = `${(mark / max) * 100}%`;
  return (
    <div className="gauge" data-tone={tone}>
      <div className="gauge-bar" role="meter" aria-label={label} aria-valuemin={0} aria-valuemax={max} aria-valuenow={Math.min(max, Math.max(0, value))}>
        {value > 0 && <i style={v(value / max)} />}<b style={{ left: at }} />
      </div>
      <div className="gauge-axis num"><span>{start}</span><span style={{ left: at }}>{markText}</span><span>{end}</span></div>
    </div>
  );
}

/** 이름과 값 한 쌍씩: 상자 대신 장부처럼 가는 선으로 줄을 맞춘다. 0 은 옅게 */
export interface LedgerItem { key: string; name: string; value: number | string; icon?: ReactNode; title?: string }
export function Ledger({ items, label, className = "" }: { items: LedgerItem[]; label: string; className?: string }) {
  return (
    <dl className={`ledger ${className}`} aria-label={label}>
      {items.map((it) => (
        <div key={it.key} data-zero={it.value === 0 || undefined} title={it.title}>
          <dt>{it.icon}{it.name}</dt><dd className="num">{typeof it.value === "number" ? it.value.toLocaleString() : it.value}</dd>
        </div>
      ))}
    </dl>
  );
}
