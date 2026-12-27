// 4.30.0 아직 보여 줄 것이 없는 자리 (ADR 050). 화면마다 달랐던 대기 글과 빨간 줄을 세 모양으로 모은다. 읽기는 hooks/useLoad.ts
//  LoadState: 판이 통째로 비었을 때. 읽는 동안은 회색 줄, 실패하면 무엇을 왜 못 읽었는지와 다시 부르는 단추
//  LoadFail: 다른 내용이 있는 판 안의 한 줄. 하던 일을 이어 갈 수 있으므로 빨강(멈춤)이 아니라 ▲ 주의다
//  NotFresh: 보던 값은 그대로인데 새로 읽지 못했을 때, 그 판 머리에 붙는 말
import { useState, type ReactNode } from "react";
import { SkeletonRows } from "./motion";
import { Empty, Word } from "./ui";

/** 보던 내용은 그대로 두었을 때 쓰는 말. 줄(LoadFail)과 머리(NotFresh)가 같은 말을 한다 */
export const STALE = "새로 불러오지 못했습니다";

/** 다시 부르는 동안에도 자리와 초점을 지킨다: 단추를 없애지 않고 글만 바꾼다 */
export function Retry({ go }: { go: () => unknown }) {
  const [busy, setBusy] = useState(false);
  const run = async () => { if (busy) return; setBusy(true); try { await go(); } finally { setBusy(false); } };
  return <button type="button" className="btn-ghost touch" aria-busy={busy || undefined} onClick={() => void run()}>{busy ? "불러오는 중" : "다시 불러오기"}</button>;
}

export default function LoadState({ what, lost, retry, rows = 3, cols = [8, 18, 4], skel, whole = false }: {
  /** 조사까지 붙인 이름: 「비용 기록을」 */ what: string; /** 실패한 이유. 비어 있으면 아직 읽는 중 */ lost?: string | null;
  retry: () => unknown; rows?: number; cols?: number[]; /** 회색 줄의 모양: 채워질 줄과 같은 높이 */ skel?: string;
  /** 탭이나 페이지가 통째로 비었을 때: 상자를 함께 그리고 그림을 크게 쓴다 */ whole?: boolean;
}) {
  const body = lost
    ? <Empty art="offline" compact={!whole} title={`${what} 불러오지 못했습니다`} action={<Retry go={retry} />}>{lost}</Empty>
    : <SkeletonRows rows={rows} cols={cols} className={skel} />;
  return whole ? <section className="card" role={lost ? "alert" : undefined}>{body}</section> : body;
}

export function LoadFail({ word = "불러오지 못했습니다", children, retry, flush = false, className = "" }: {
  word?: string; children?: ReactNode; retry?: () => unknown; /** 이미 안쪽 여백이 있는 상자 안 */ flush?: boolean; className?: string;
}) {
  return (
    <div role="alert" className={`dlg-wait ${className}`} data-flush={flush || undefined}>
      <Word tone="warn" shape="warn">{word}</Word>
      <span>{children}</span>
      {retry && <Retry go={retry} />}
    </div>
  );
}

export function NotFresh({ lost }: { lost: string }) {
  return lost ? <span role="status" title={lost}><Word tone="warn" shape="warn">{STALE}</Word></span> : null;
}
