// Engine 4.18.0 · Platform 4.70.0 · 팀장 「주간보고 취합」 (통합 실행계획안 10장 · WR-01, ADR 071)
//  - 금요일 취합은 제출한 글만 읽는다. 팀원의 제출 전 초안 · 확인 질문 · 근거 기록 · AI 설정은 이 화면과 PPT 에 오지 않는다
//  - 양식 대조는 판단만 보이고 아무것도 잇지 않는다. 비슷한 이름은 후보로 두고 팀장이 고른다
//  - 시험 출력은 원본 양식 복사본에 과제 하나만 고정 시험 줄로 넣는다. 팀 초안 판본으로 남지 않는다
//  - 초안을 만든 뒤 다시 낸 입력은 바뀐 줄 수로 알리고 [새 판본 만들기] 를 권한다. 앞 판은 지우지 않는다
import { useEffect, useState, type CSSProperties } from "react";
import { ChevronDown } from "lucide-react";
import { IconDownload, IconRefresh } from "./icons/AxIcons";
import { api, fmtTime, type WeeklyBoard, type WeeklyMapBox, type WeeklyTrial } from "../api/client";
import ActionButton from "./ActionButton";
import LoadState from "./LoadState";
import StatStrip from "./StatStrip";
import { Fold } from "./motion";
import { Card, Word } from "./ui";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;

const MAP_WORD: Record<string, [string, "accent" | "warn" | "muted", "ok" | "warn" | "idle"]> = {
  same: ["양식과 같음", "accent", "ok"], similar: ["이름이 조금 다름", "warn", "warn"], missing: ["양식에 없음", "warn", "warn"],
};

function boxText(b: WeeklyMapBox): string {
  if (!b) return "머리 줄 없음";
  return b.status === "same" ? b.heading : `${b.heading} (비슷함)`;
}

export default function WeeklyCollectPanel({ toast }: { toast: Toast }) {
  const [data, setData] = useState<WeeklyBoard | null>(null);
  const [lost, setLost] = useState("");
  const [open, setOpen] = useState("");
  const [pick, setPick] = useState("");
  const [trial, setTrial] = useState<WeeklyTrial | null>(null);

  const load = async (): Promise<boolean> => {
    try {
      const got = await api.weeklyBoard(data?.week ?? "");
      setData(got); setTrial(got.trial); setLost("");
      if (!pick && got.items[0]) setPick(got.items[0].id);
      return true;
    } catch (e: any) { if (data) toast(e.message, "err"); else setLost(e.message); return false; }
  };
  useEffect(() => { void load(); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  if (!data) return <Card title="주간보고 취합"><LoadState what="이번 주 제출 현황을" lost={lost} retry={load} rows={5} cols={[10, 6, 5]} /></Card>;

  const act = async (fn: () => Promise<unknown>, ok: string): Promise<boolean> => {
    try { await fn(); toast(ok, "ok"); await load(); return true; }
    catch (e: any) { toast(e.message || String(e), "err"); return false; }
  };
  const { status, lines, draft, after_draft: after, setup } = data;
  const conflicts = data.items.reduce((n, it) => n + it.conflicts.length, 0);
  const over = (role: "result" | "plan") => lines[role].overflow_from;
  const needNew = !!draft && (after.changed_lines > 0 || after.resubmitted.length > 0);
  const tpl = setup.template;

  return (
    <div className="space-y-5">
      <Card title={<>주간보고 취합 <span className="sec-n num">{data.week}</span></>}
        right={<ActionButton icon={<IconRefresh className="h-4 w-4" />} done="새로 읽음" onAction={load}>다시 읽기</ActionButton>}>
        <StatStrip band label="이번 주 주간보고 현황" items={[
          { key: "sub", label: "제출", value: `${status.submitted} / ${status.total}`, unit: "명",
            note: status.missing.length ? `미제출 ${status.missing.join(", ")}` : status.total ? "모두 제출" : undefined, tone: status.missing.length ? "warn" : undefined },
          { key: "cf", label: "수치가 다른 줄", value: conflicts, unit: "건", note: conflicts ? "둘 다 남김" : undefined, tone: conflicts ? "warn" : undefined },
          { key: "res", label: "실적 칸", value: `${lines.result.count} / ${lines.max}`, unit: "줄",
            note: over("result") ? `「${over("result")}」부터 넘침` : undefined, tone: over("result") ? "danger" : undefined },
          { key: "plan", label: "계획 칸", value: `${lines.plan.count} / ${lines.max}`, unit: "줄",
            note: over("plan") ? `「${over("plan")}」부터 넘침` : undefined, tone: over("plan") ? "danger" : undefined },
        ]} />
        <p className="px-5 pt-3 text-sm text-fg-muted max-md:px-4">팀원이 제출한 글만 모읍니다. 제출 전 초안 · 확인 질문 · 근거 기록은 이 화면과 PPT에 들어가지 않습니다. 넘치는 줄은 줄이지 않고 알리기만 합니다.</p>
        {status.unassigned.length > 0 && <p className="px-5 pt-2 text-sm max-md:px-4"><Word tone="warn" shape="warn">담당 미지정</Word> {status.unassigned.join(", ")}</p>}
        <ul className="roster mt-3 border-t border-line" style={{ "--cols": "minmax(0,1.6fr) minmax(0,1fr) 8rem 6.5rem" } as CSSProperties}>
          {data.items.map((it) => (
            <li key={it.id} data-open={open === it.id || undefined}>
              <div className="roster-row">
                <div><b>{it.title}</b><small>{it.owners.map((o) => `${o.name}${o.submitted_at ? "" : "(미제출)"}`).join(" · ") || "담당 없음"}</small></div>
                <div>{it.co_owned ? <Word shape="idle">공동 담당 {it.owners.length}명</Word> : <Word>단독 담당</Word>}</div>
                <div>{it.conflicts.length ? <Word tone="warn" shape="warn">수치 다름 {it.conflicts.length}</Word>
                  : it.submitted === it.owners.length && it.owners.length ? <Word tone="accent" shape="ok">제출됨</Word>
                  : <Word shape="idle">{it.submitted} / {it.owners.length} 제출</Word>}</div>
                <div className="text-right"><button className="btn-quiet" aria-expanded={open === it.id} aria-label={`${it.title} 모은 글 보기`}
                  onClick={() => setOpen(open === it.id ? "" : it.id)}>모은 글<ChevronDown className="roster-turn h-4 w-4" aria-hidden /></button></div>
              </div>
              <Fold open={open === it.id} lazy>
                <div className="roster-more weekly-lines">
                  <div><span className="label">실적</span>{it.result_lines.length ? <ul>{it.result_lines.map((l) => <li key={l}>{l}</li>)}</ul> : <p className="text-fg-muted">(입력 없음)</p>}</div>
                  <div><span className="label">다음 주 계획</span>{it.plan_lines.length ? <ul>{it.plan_lines.map((l) => <li key={l}>{l}</li>)}</ul> : <p className="text-fg-muted">(입력 없음)</p>}</div>
                  {it.conflicts.length > 0 && <div className="weekly-wide"><span className="label">담당끼리 수치가 다른 줄</span><ul>{it.conflicts.map((c) => <li key={c}>{c}</li>)}</ul></div>}
                </div>
              </Fold>
            </li>
          ))}
        </ul>
        <div className="set-row border-t border-line">
          <span>{draft ? <>팀 초안 {draft.version}판 · {fmtTime(draft.created_at)}
            <small>{needNew ? `초안 뒤 다시 낸 입력: ${after.resubmitted.join(", ") || "있음"} · 바뀐 줄 ${after.changed_lines}줄` : "초안 뒤 바뀐 제출이 없습니다."}</small></>
            : <>아직 팀 초안이 없습니다<small>지금까지 제출한 글로 등록 양식 PPT를 만듭니다. 원본 양식은 바뀌지 않습니다.</small></>}</span>
          <span className="flex flex-wrap gap-2">
            {draft && <a className="btn-quiet" href={api.weeklyDraftUrl(data.week)}><IconDownload className="h-4 w-4" />초안 받기</a>}
            <ActionButton className={needNew || !draft ? "btn-primary" : "btn-ghost"} done="만듦" disabled={data.locked || !tpl}
              title={tpl ? "" : "양식을 먼저 올려 주세요"}
              onAction={() => act(() => api.weeklyMakeDraft(data.week), draft ? "새 판본을 만들었습니다. 앞 판은 그대로 둡니다." : "팀 초안을 만들었습니다.")}>
              {draft ? "새 판본 만들기" : "팀 초안 만들기"}</ActionButton>
            <ActionButton done={data.locked ? "풀림" : "확정됨"}
              onAction={() => act(() => api.weeklyLock(data.week, !data.locked), data.locked ? "확정을 풀었습니다." : "이번 주를 확정했습니다. 팀원은 더 고칠 수 없습니다.")}>
              {data.locked ? "확정 풀기" : "이번 주 확정"}</ActionButton>
          </span>
        </div>
      </Card>

      <Card title={<>양식 · 과제 연결 {setup.map && <span className="sec-n num">{setup.map.count.same + setup.map.count.similar} / {setup.map.items.length}</span>}</>}>
        {tpl ? (
          <dl className="facts px-5 py-3 max-md:px-4">
            <div><dt>등록 양식</dt><dd>{tpl.filename}{!tpl.file_present && <> · <Word tone="danger" shape="stop">서버에 파일 없음</Word></>}</dd></div>
            <div><dt>올린 때</dt><dd>{fmtTime(tpl.uploaded_at)} · 지문 <code>{tpl.sha256}</code></dd></div>
            <div><dt>자리</dt><dd>{tpl.mode === "textbox" ? "「실 적」 · 「계 획」 글상자" : tpl.mode === "table" ? "과제 · 실적 · 계획 표" : "찾지 못함"} · {tpl.slides}쪽</dd></div>
          </dl>
        ) : (
          <div className="flex flex-wrap items-center justify-between gap-3 px-5 py-3 max-md:px-4">
            <p className="text-sm text-fg-muted">등록한 양식이 없습니다. Slack App Home의 [양식 올리기]로 쓰던 주간보고 PPT를 올려 주세요.</p>
            <a className="btn-ghost" href="/assets/templates/weekly_sample_template.pptx" download="선행연구팀_주간업무보고_샘플양식.pptx">
              <IconDownload className="h-4 w-4" />기본 샘플 양식 받기
            </a>
          </div>
        )}
        {setup.issues.length > 0 && <ul className="weekly-issues border-t border-line">{setup.issues.map((i) => <li key={i.key}><Word tone="warn" shape="warn">확인</Word> {i.text}</li>)}</ul>}
        {setup.map && (
          <ul className="roster border-t border-line" style={{ "--cols": "minmax(0,1.3fr) minmax(0,1fr) minmax(0,1fr) 8.5rem" } as CSSProperties}>
            {setup.map.items.map((r) => {
              const w = MAP_WORD[r.status];
              const row = setup.items.find((x) => x.id === r.id);
              return (
                <li key={r.id}>
                  <div className="roster-row">
                    <div><b>{r.title}</b><small>{row?.project_ids.length ? `AX 과제 ${row.project_ids.length}개 연결` : row?.candidates.length ? `AX 과제 후보: ${row.candidates.map((c) => c.name).join(", ")}` : "연결한 AX 과제 없음"}</small></div>
                    <div><small>실적 칸</small>{boxText(r.result)}</div>
                    <div><small>계획 칸</small>{boxText(r.plan)}</div>
                    <div className="text-right">{w && <Word tone={w[1]} shape={w[2]}>{w[0]}</Word>}
                      {row && !row.project_ids.length && row.candidates[0] && (
                        <ActionButton className="btn-quiet mt-1" done="이음" onAction={() => act(() => api.weeklyLinkItem(r.id, [row.candidates[0].project_id]), `「${r.title}」에 ${row.candidates[0].name}을 이었습니다.`)}>
                          후보 잇기</ActionButton>)}
                    </div>
                  </div>
                </li>
              );
            })}
          </ul>
        )}
        {setup.map && setup.map.headings.some((h) => !h.skip) && (
          <p className="border-t border-line px-5 py-3 text-sm text-fg-muted max-md:px-4">양식에는 있으나 보고 과제로 등록하지 않은 머리 줄: {setup.map.headings.filter((h) => !h.skip).map((h) => h.heading).join(", ")}</p>
        )}
      </Card>

      <Card title="양식 시험 출력">
        <div className="set-row">
          <span>과제 하나만 원본 양식의 복사본에 넣어 자리와 줄 모양을 봅니다
            <small>시험 줄은 고정 문구입니다. 원본 양식과 팀 초안 판본은 바뀌지 않습니다.</small></span>
          <span className="flex flex-wrap items-center gap-2">
            <select className="input !w-auto" aria-label="시험할 보고 과제" value={pick} onChange={(e) => setPick(e.target.value)}>
              {data.items.map((it) => <option key={it.id} value={it.id}>{it.title}</option>)}
            </select>
            <ActionButton className="btn-ghost" done="만듦" disabled={!tpl || !pick}
              onAction={async () => { try { setTrial(await api.weeklyTrial(pick)); return true; } catch (e: any) { toast(e.message || String(e), "err"); return false; } }}>시험 출력</ActionButton>
            {trial && <a className="btn-quiet" href={api.weeklyTrialUrl()}><IconDownload className="h-4 w-4" />받기</a>}
          </span>
        </div>
        {trial && (
          <div className="border-t border-line px-5 py-3 text-sm max-md:px-4" role="status">
            <p>{trial.item} · {fmtTime(trial.at)}{!trial.current && <> · <Word tone="warn" shape="warn">지금 양식과 다른 양식으로 만든 시험</Word></>}</p>
            {(["result", "plan"] as const).map((role) => {
              const s = trial.styles[role];
              if (!s) return null;
              const one = (st: typeof s.heading) => st ? `${st.size_pt ?? "?"}pt${st.bold ? " 굵게" : ""}${st.bullet ? " · 글머리 기호" : ""}${st.font ? ` · ${st.font}` : ""}` : "없음";
              return <p key={role} className="text-fg-secondary">{role === "result" ? "실적" : "계획"} 칸 · 머리 줄 {one(s.heading)} · 세부 줄 {one(s.detail)}</p>;
            })}
            {trial.warnings.map((w) => <p key={w}><Word tone="warn" shape="warn">확인</Word> {w}</p>)}
            <p className="text-fg-muted">PowerPoint에서 열어 줄 위치와 글자 모양이 지난 보고와 같은지 확인해 주세요.</p>
          </div>
        )}
      </Card>
    </div>
  );
}
