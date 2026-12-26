// Platform 4.30.0 · 수치 띠 (ADR 050). 똑같은 카드를 나란히 세우는 대신 숫자를 한 줄에 놓고 가는 선으로만 나눈다.
//  - 숫자는 본문과 같은 글꼴 · 같은 잉크색이다. 살펴야 할 값은 뒤따르는 글자(note)에만 상태 색이 붙는다
//  - 한 줄에 다 서지 않으면 반씩 접는다(여섯 = 3 + 3, 넷 = 2 + 2). 마지막 칸만 떨어져 보이지 않는다
//  - onClick 이 있으면 칸 전체가 단추다(오른쪽 위 화살표는 손을 대면 나타난다)
import type { CSSProperties, ReactNode } from "react";
import { AnimatedNumber } from "./motion";
import { IconOpen } from "./icons/AxIcons";

export interface Stat {
  key: string; label: string; value: number | string; unit?: string; note?: ReactNode; tone?: "danger" | "warn"; title?: string; onClick?: () => void;
}

export default function StatStrip({ items, label, dense = false, band = false, className = "" }: {
  items: Stat[]; label: string; /** 좁은 카드 안 */ dense?: boolean; /** 카드 머리 바로 아래 띠. 여백을 바깥에 두어야 왼쪽 끝 선이 잘려 나간다 */ band?: boolean; className?: string;
}) {
  const n = items.length;
  const strip = (
    <ul className={`stats ${className}`} data-dense={dense || undefined} data-n={n} aria-label={label}
      style={{ "--n": n, "--fold": n > 3 ? Math.ceil(n / 2) : n } as CSSProperties}>
      {items.map((s) => {
        const body = (
          <>
            <span className="stat-label">{s.label}{s.onClick && <IconOpen className="stat-open h-4 w-4" />}</span>
            <span className="stat-line">
              <AnimatedNumber value={typeof s.value === "number" ? s.value.toLocaleString() : s.value} className="stat-value num" />{s.unit && s.value !== "" && <span className="stat-unit">{s.unit}</span>}
              {s.note && <span className="stat-note" data-tone={s.tone}>{s.note}</span>}
            </span>
          </>
        );
        return (
          <li key={s.key} data-zero={s.value === 0 || undefined}>
            {s.onClick ? <button type="button" className="stat" title={s.title} onClick={s.onClick}>{body}</button> : <div className="stat" title={s.title}>{body}</div>}
          </li>
        );
      })}
    </ul>
  );
  return band ? <div className="stats-band">{strip}</div> : strip;
}
