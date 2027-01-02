// Platform 4.87.0 · 팀장 화면에 나에게 연결되어 보이는 근거 (5.0 단위 12, ADR 089)
//  당사자가 같은 근거를 보고 잘못 연결된 기여를 정정 요청한다(설계안 9.4 의 6). 받은 지원 약속에 수락 · 기한 조율로 답한다.
//  개인방 · 개인 초안은 팀장 화면에 보이지 않는다는 사실을 함께 적는다.
import { leadApi, type MemberEvidence } from "../api/lead";
import useLoad from "../hooks/useLoad";
import { askValue } from "../lib/ask";
import { newRequestId } from "../lib/requestNumber";
import ActionButton from "./ActionButton";
import LoadState from "./LoadState";
import { Card, Empty, Word } from "./ui";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;
const SECTION: Record<string, string> = { assigned: "맡은 결과", confirmed: "확인된 결과", external: "외부 의존", contribution: "기여 근거" };

export default function MyLeadEvidenceCard({ toast }: { toast: Toast }) {
  const { data, lost, load } = useLoad(() => leadApi.mine());
  const correct = async (e: MemberEvidence) => {
    const reason = await askValue({ title: "이 근거의 정정을 요청할까요?", ok: "정정 요청", facts: [["근거", e.label]],
      body: "팀장이 사유를 확인합니다. 받아들이면 다음 요약과 집계에서 빠집니다.", field: { label: "정정할 이유", placeholder: "예: 이 단계는 공동 담당이었고 계산 검토는 제가 하지 않았습니다." } });
    if (!reason) return false;
    try { await leadApi.requestCorrection(e.key, reason, newRequestId()); toast("정정을 요청했습니다.", "ok"); await load(); return true; }
    catch (err: any) { toast(err.message, "err"); return false; }
  };
  const answer = async (id: string, kind: "accepted" | "adjusted") => {
    let due = "";
    if (kind === "adjusted") {
      const v = await askValue({ title: "새 기한을 제안할까요?", ok: "기한 제안", field: { label: "새 기한 (YYYY-MM-DD)", placeholder: "2027-01-08" } });
      if (!v) return false;
      due = v.trim();
    }
    try { await leadApi.answerSupport(id, kind, due); toast(kind === "accepted" ? "수락했습니다." : "새 기한을 제안했습니다.", "ok"); await load(); return true; }
    catch (err: any) { toast(err.message, "err"); return false; }
  };
  const pending = new Set((data?.corrections ?? []).filter((c) => c.status === "requested").map((c) => c.evidence_key));
  return (
    <Card title="팀장 화면에 보이는 내 근거">
      {!data ? <LoadState what="내 근거를" lost={lost} retry={load} rows={3} /> : <>
        <p className="measure px-5 pt-3 text-sm text-fg-muted max-md:px-4">{data.note}</p>
        {data.support.length > 0 && (
          <ul className="divide-y divide-line px-5 max-md:px-4">{data.support.map((s) => (
            <li key={s.id} className="flex flex-wrap items-center gap-2 py-3 text-sm">
              <span className="min-w-0 flex-1"><b>{s.kind_label}</b> · {s.what}<span className="block text-fg-muted">기한 {s.due_date || "미정"}{s.evidence.length > 0 && ` · 근거 ${s.evidence.map((e) => e.label).join(", ")}`}</span></span>
              <Word tone={s.status === "open" ? "warn" : "muted"}>{s.status_label}</Word>
              {(s.status === "open" || s.status === "adjusted") && <>
                <ActionButton className="btn-ghost" done="수락함" onAction={() => answer(s.id, "accepted")}>수락</ActionButton>
                <ActionButton className="btn-quiet" done="제안함" onAction={() => answer(s.id, "adjusted")}>기한 조율</ActionButton></>}
            </li>))}</ul>)}
        {data.evidence.length === 0 ? <Empty art="done" compact>나에게 연결된 공식 근거가 없습니다.</Empty> : (
          <ul className="divide-y divide-line px-5 max-md:px-4">{data.evidence.map((e) => (
            <li key={e.key} className="flex flex-wrap items-center gap-2 py-2.5 text-sm">
              <Word tone="muted">{SECTION[e.section] ?? e.section}</Word>
              <span className="min-w-0 flex-1">{e.project_name && <span className="text-fg-muted">{e.project_name} · </span>}{e.label}</span>
              {e.excluded ? <Word tone="neutral">정정 반영됨</Word> : pending.has(e.key) ? <Word tone="warn">정정 확인 대기</Word>
                : <ActionButton className="btn-quiet" done="요청함" onAction={() => correct(e)}>정정 요청</ActionButton>}
            </li>))}</ul>)}
        {data.corrections.some((c) => c.status !== "requested") && (
          <p className="px-5 pb-3 text-xs text-fg-muted max-md:px-4">판단 사유: {data.corrections.filter((c) => c.status !== "requested").map((c) => `${c.status_label} · ${c.decision_reason}`).join(" / ")}</p>)}
      </>}
    </Card>
  );
}
