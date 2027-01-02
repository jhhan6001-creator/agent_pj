// Platform 4.88.0 · 코파일럿 머리의 「역할 · 질문 대상 · 고정 · 역할 선택」 한 줄 (RD-AX 5.0 작업 단위 10, ADR 090)
//  · 한 명의 코파일럿으로 보이되 지금 역할은 분명하게: `AX · 선임 연구원 / P17 › 설계함 › J2 / [고정] [자동 ▾]` (v1.2 27.3)
//  · 역할 이유는 근거 문장으로 펼친다(내부 점수 없음). 역할을 바꿔도 방 · 첨부 · 질문 · 스크롤은 그대로다
//  · 「화면 따라가기」와 「역할 자동」은 따로다. 고정하면 다른 화면으로 옮겨도 질문 대상이 남는다
//  · 수동 역할은 이번 요청에만 적용한다. 「유지」를 켜야 이 대화에서 계속 쓴다
import { useState } from "react";
import type { CopilotAx, CopilotReview } from "../api/client";
import type { AxSelection } from "../lib/axSelection";
import { MODE_LABEL, MODES, type AxMode } from "../lib/copilotSurfaces";
import { tie } from "../lib/text";

export function CopilotAxBar({ ax, where, sel, pinned, canPin, mode, keepMode, onPin, onClearSel, onMode, onKeepMode }: {
  /** 마지막 답의 역할. 아직 없으면 null */ ax: CopilotAx | null;
  /** 질문 대상 경로(과제 › 화면) */ where: string;
  sel: AxSelection | null; pinned: boolean; canPin: boolean; mode: AxMode; keepMode: boolean;
  onPin: () => void; onClearSel: () => void; onMode: (m: AxMode) => void; onKeepMode: (v: boolean) => void;
}) {
  const [why, setWhy] = useState(false);
  return (
    <div className="cop-ax" data-copilot-ax>
      <div className="cop-ax-row">
        <span className="cop-ax-where" title={where}>
          {ax ? (
            <button type="button" className="cop-ax-role" aria-expanded={why} onClick={() => setWhy((v) => !v)} title="이 역할로 답한 이유">
              AX · {ax.label}
            </button>
          ) : <b className="cop-ax-role">AX</b>}
          <span className="truncate">{where}{sel ? ` › ${sel.label}` : ""}</span>
        </span>
        {canPin && (
          <button type="button" className="btn-quiet" aria-pressed={pinned} onClick={onPin}
            title={pinned ? "고정을 풀면 지금 화면을 다시 따라갑니다" : "다른 화면으로 옮겨도 이 대상에 묻습니다"}>{pinned ? "고정됨" : "고정"}</button>
        )}
        <label className="cop-ax-mode">
          <span className="sr-only">이번 요청의 역할</span>
          <select value={mode} onChange={(e) => onMode(e.target.value as AxMode)} aria-label="이번 요청의 역할">
            {MODES.map((m) => <option key={m} value={m}>{MODE_LABEL[m]}</option>)}
          </select>
        </label>
      </div>
      {why && ax && <p className="cop-ax-why">{tie(ax.reason)}{ax.target?.note ? ` ${ax.target.note}` : ""}</p>}
      {sel && (
        <p className="cop-ax-sel" data-copilot-selection>
          <span title={sel.text}>현재 선택 · {tie(sel.text.slice(0, 80))}</span>
          <button type="button" className="btn-quiet" onClick={onClearSel}>선택 해제</button>
        </p>
      )}
      {mode !== "auto" && (
        <label className="cop-ax-keep"><input type="checkbox" checked={keepMode} onChange={(e) => onKeepMode(e.target.checked)} />
          이 대화에서 「{MODE_LABEL[mode]}」 유지</label>
      )}
    </div>
  );
}

const KIND_WORD: Record<string, string> = { calc: "계산", approved: "승인 기준", measured: "실측", reference: "참조 사례", user: "제시값", assumption: "가정" };

/** 선임 연구원 검토의 펼침: 근거 · 가장 약한 가정 · 대안 · 다음 확인 · 결정의 수명. 기본은 접혀 있다 */
export function ReviewDetails({ r }: { r: CopilotReview }) {
  return (
    <details className="cop-review" data-copilot-review>
      <summary>근거 · 다음 확인 <span className="num">{r.verdict}</span></summary>
      <ul>{r.evidence.map((e, i) => <li key={i}><small>{KIND_WORD[e.kind] ?? e.kind}</small> {tie(e.text)}</li>)}</ul>
      {r.weakest_assumption && <p><b>가장 약한 가정</b> {tie(r.weakest_assumption)}</p>}
      {r.alternative && <p><b>대안</b> {tie(r.alternative.text)} <small>{r.alternative.status}</small></p>}
      {r.min_check && <p><b>다음 확인</b> {r.min_check.step} · {tie(r.min_check.what)}</p>}
      {r.life && <p><b>결정 상태</b> {r.life.status}{r.life.reopen_on?.length ? ` · 다시 볼 때: ${r.life.reopen_on.join(", ")}` : ""}</p>}
      <p className="cop-note">읽기 전용 검토입니다. 아무것도 바꾸지 않았고 AI 모델을 부르지 않았습니다.</p>
    </details>
  );
}
