// Platform 4.86.0 · 동시 수정 세 값 비교 (5.0 단위 09, ADR 086).
// 헌장 · 기획 문단 · 기준판 작업안이 같은 모양으로 보여 준다: 편집 시작 · 현재 팀 값(누가 · 언제) · 내 입력.
// 먼저 저장된 값은 그대로이고, 내 입력은 서버의 개인 초안(본인만 봄)에 이미 남아 있다. 숫자는 평균 내지 않는다.
import { useEffect, useState } from "react";
import { api, fmtTime, type EditConflictDetail, type EditConflictItem, type EditDraft, type EditDraftKind } from "../api/client";
import { Word } from "./ui";

const who = (by?: string) => (by ? by.split("@")[0] : "");

export function EditClash({ detail, show, onUseCurrent, onClose }: {
  detail: EditConflictDetail;
  /** 값을 사람이 읽는 글자로 (없으면 그대로) */
  show?: (c: EditConflictItem, v: any) => string;
  /** [현재 팀 값 사용]: 그 칸의 내 입력을 버리고 팀 값을 따른다 */
  onUseCurrent?: (c: EditConflictItem) => void;
  /** [편집 닫기]: 내 입력은 초안에 남겨 두고 닫는다 */
  onClose?: () => void;
}) {
  const text = (c: EditConflictItem, v: any) => {
    if (v === null || v === undefined || v === "") return "비어 있음";
    return show ? show(c, v) : typeof v === "object" ? JSON.stringify(v) : String(v);
  };
  const rows = detail.conflicts.filter((c) => !c.rule);
  const rule = detail.conflicts.find((c) => c.rule);
  return (
    <div className="edit-clash" role="alert">
      <Word tone="warn" shape="warn" wrap>{detail.message}</Word>
      {rule && <p>{rule.label}</p>}
      {rows.map((c) => (
        <div key={c.field} className="edit-clash-row">
          <p className="edit-clash-name">{c.label || c.field}</p>
          <dl className="facts">
            {detail.code !== "base_required" && <div><dt>편집 시작</dt><dd>{text(c, c.base)}</dd></div>}
            <div><dt>현재 팀 값{c.by ? ` · ${who(c.by)}` : ""}{c.at ? ` · ${fmtTime(c.at)}` : ""}</dt><dd>{text(c, c.current)}</dd></div>
            <div><dt>내 입력</dt><dd>{text(c, c.mine)}</dd></div>
          </dl>
          {onUseCurrent && <button type="button" className="btn-ghost" onClick={() => onUseCurrent(c)}>현재 팀 값 사용</button>}
        </div>
      ))}
      {!!detail.linked?.length && <p className="text-sm">연결된 검사 {detail.linked.length}건: {detail.linked.map((l) => l.title).join(", ")}. 내 값이 들어가면 다시 확인합니다.</p>}
      <p className="text-sm text-fg-muted">
        {detail.draft ? "내 입력은 본인만 보는 내 초안에 남겨 두었습니다." : "내 입력은 이 화면에만 있습니다. 창을 닫으면 사라집니다."}
        {rows.length > 0 && " 그대로 저장하면 내 입력으로 바꿉니다."}
      </p>
      {onClose && <div><button type="button" className="btn-quiet" onClick={onClose}>내 초안에 두고 닫기</button></div>}
    </div>
  );
}

/** 편집기를 열 때: 이 대상에 남겨 둔 내 초안이 있으면 [불러오기] · [지우기] */
export function MyDraftNote({ projectId, kind, targetId, onLoad }: {
  projectId: string; kind: EditDraftKind; targetId: string; onLoad: (d: EditDraft) => void;
}) {
  const [draft, setDraft] = useState<EditDraft | null>(null);
  useEffect(() => {
    let live = true;
    api.editDrafts({ project_id: projectId, kind, target_id: targetId })
      .then((r) => { if (live) setDraft(r.items[0] ?? null); }).catch(() => undefined);
    return () => { live = false; };
  }, [projectId, kind, targetId]);
  if (!draft) return null;
  const drop = () => { void api.dropEditDraft(draft.id).catch(() => undefined); setDraft(null); };
  return (
    <div className="edit-draft-note">
      <span>저장하지 못한 내 초안이 있습니다 · <span className="num">{fmtTime(draft.updated_at)}</span></span>
      <span>
        <button type="button" className="btn-ghost" onClick={() => { onLoad(draft); setDraft(null); }}>불러오기</button>
        <button type="button" className="btn-quiet" onClick={drop}>지우기</button>
      </span>
    </div>
  );
}
