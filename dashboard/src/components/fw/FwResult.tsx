// Platform 4.30.0 · 펌웨어 검증 빌드의 결과 (ADR 046 · 050)
//  PC 시험 · 대상 빌드 · 실보드 시험은 서로 대신하지 않는다. 그래서 한 줄의 홈 위에 세 자리로 놓고, 홈은 확인한 데까지만 찬다.
//  광점은 마지막으로 확인한 자리에 선다. 실보드 시험 자리는 이 화면이 하지 않으므로 늘 빈 고리다.
import type { CSSProperties } from "react";
import type { FwRun, FwSource } from "../../api/client";
import { badgeParts, byteText, fwFixes, pinWarnings, proofsOf, sizeChange, stepNote, stepStates, type State } from "../../lib/bench";
import { knit } from "../../lib/text";
import { Dots, Word } from "../ui";

type Memory = { flash_kb: number | null; ram_kb: number | null };
/** 홈 위의 점: 확인함은 청록으로 채우고, 멈춘 자리는 빨강 네모, 아직이면 고리 */
const dot = (s: State) => (s.tone === "neutral" ? "on" : s.tone === "danger" || s.tone === "warn" || s.tone === "run" ? s.tone : undefined);

export function Proofs({ run, memory }: { run?: FwRun; memory?: Memory }) {
  const list = proofsOf(run), light = list.map((p) => p.done).lastIndexOf(true);
  const pc = run?.result?.pc, t = run?.result?.target, left = (pc?.total ?? 0) - (pc?.passed ?? 0);
  return (
    <ol className="proofs" aria-label="확인한 증거">
      {list.map((p, i) => (
        <li key={p.key} className="proof" data-through={(p.done && list[i + 1]?.done) || undefined}>
          <i className="proof-dot" data-tone={dot(p.state)} data-light={i === light || undefined} aria-hidden />
          <h3>{p.name}</h3>
          {p.key === "pc" && pc?.total ? (
            <p className="proof-fig"><b className="num">{pc.passed ?? 0}</b><span className="num">/ {pc.total} 통과</span>{left > 0 && <Word tone="danger">{left}개 실패</Word>}</p>
          ) : p.key === "target" && t?.status === "built" ? (
            <>
              <dl className="mems"><Mem name="Flash" used={t.flash_bytes} cap={memory?.flash_kb} /><Mem name="RAM" used={t.ram_bytes} cap={memory?.ram_kb} /></dl>
              {sizeChange(t) && <p className="proof-why">{sizeChange(t)}</p>}
              <p className="proof-why"><Dots items={badgeParts(t.verification_badge)} /></p>
            </>
          ) : <><p className="proof-state"><Word tone={p.state.tone}>{p.state.text}</Word></p>{p.why && <p className="proof-why">{knit(p.why)}</p>}</>}
        </li>
      ))}
    </ol>
  );
}
function Mem({ name, used, cap }: { name: string; used?: number; cap?: number | null }) {
  if (used === undefined) return null;
  const share = cap ? used / (cap * 1024) : null;
  return (
    <div data-over={(share ?? 0) > 1 || undefined}>
      <dt>{name}</dt>
      <dd><span className="mem-bar" aria-hidden>{share !== null && <i style={{ "--to": `${Math.min(100, share * 100)}%` } as CSSProperties} />}</span><b className="num">{byteText(used)}</b><span className="num">{cap ? `/ ${cap} KB` : ""}</span></dd>
    </div>
  );
}

/** 고칠 것과 확인할 것. 시험이 남긴 출력은 그대로 보인다 */
export function Fixes({ run }: { run: FwRun }) {
  const fixes = fwFixes(run.steps), notes = pinWarnings(run.steps);
  if (!fixes.length && !notes.length) return null;
  return (
    <section className="side-part run-part" aria-label="고칠 것과 확인할 것">
      {fixes.length > 0 && <>
        <div className="side-h"><h3>고칠 것</h3><span className="num">{fixes.length}건</span></div>
        <ul className="run-fixes">{fixes.map((f) => <li key={f.key}><b className="num">{f.name}</b><p>{knit(f.text)}</p>{f.out && <pre className="raw">{f.out}</pre>}</li>)}</ul>
      </>}
      {notes.map((n) => <p key={n} className="run-note"><Word tone="warn" shape="warn"><span className="sr-only">확인할 것</span></Word><span>{knit(n)}</span></p>)}
    </section>
  );
}

/** 변경안으로 만든 판본: 어느 파일을 왜 바꿨나 */
export function ChangeFacts({ source, from }: { source: FwSource; from?: string }) {
  const c = source.change;
  if (!c) return null;
  const rows: [string, string][] = [["파일", `${c.path} ${c.hunks}곳`], ["요구사항", c.requirement_ids.join(", ")], ["함께 볼 시험", c.tests.join(", ")], ["가정", c.assumptions.join(" ")]];
  return (
    <section className="side-part run-part" aria-label="바뀐 것">
      <div className="side-h"><h3>{from ? `${from}에서 바뀐 것` : "바뀐 것"}</h3></div>
      <dl className="facts">{rows.filter(([, v]) => v).map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
    </section>
  );
}

/** 진행한 단계: 과제 계기판과 같은 홈. 막힌 자리는 처음 멈춘 단계 하나에만 색이 붙는다 */
export function RunTrail({ run }: { run: FwRun }) {
  const states = stepStates(run.steps, run.status === "running");
  return (
    <div className="trail run-trail"><section aria-label="진행한 단계"><ol>
      {run.steps.map((s, i) => {
        const at = states[i], note = stepNote(s);
        return (
          <li key={s.key} className="stop" aria-current={at.tone === "run" ? "step" : undefined}>
            <i className="trail-dot" data-tone={dot(at)} aria-hidden />
            <div className="trail-row"><p><b>{s.label}</b>{at.text === "끝남" ? <span className="sr-only">끝남</span> : <Word tone={at.tone}>{at.text}</Word>}</p>{note && <p>{knit(note)}</p>}</div>
          </li>
        );
      })}
    </ol></section></div>
  );
}
