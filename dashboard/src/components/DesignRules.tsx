// v0.85 설계 · 검토 기준 (구 '경험 규칙' learned_rules): 팀원 모두 읽고 제안하고, 팀장이 확정 · 수정 · 삭제한다
//  4.30.0 (ADR 050): 왼쪽은 정해진 기준, 오른쪽은 그 기준이 될 제안이다. 확정하면 줄이 오른쪽에서 왼쪽 제자리로 옮겨 간다
//   · 갈래 이름이 왼쪽 칸에 서고 기준 문장이 주인공이다. 근거가 몇 번 쌓였는지는 글로만 적는다
//   · 고치기 · 적용 중지 · 삭제는 그 줄을 펼쳐서 한다. 멈춘 기준은 사라지지 않고 「보관한 기준」에 남아 다시 쓸 수 있다
import { useCallback, useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { IconEdit, IconShield, IconTeam, type AxIconType } from "./icons/AxIcons";
import { api, fmtDay, type Project, type Rule } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { ask } from "../lib/ask";
import { useIsMobile } from "../hooks/useIsMobile";
import { useFlip } from "../lib/flip";
import { RULE_FIELDS, ruleField, ruleLabel, shelveRules, type RuleField } from "../lib/rules";
import { ROLE_ICON } from "../lib/workIcons";
import { KindMark } from "./AgentMark";
import { Disclosure, Fold, SkeletonRows } from "./motion";
import { ProjectTag } from "./ProjectThumb";
import { SegChoice } from "./SegTabs";
import { Dots, Empty } from "./ui";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;
const FIELD_ICON: Record<RuleField, AxIconType> = { general: IconTeam, hw: ROLE_ICON.hw, fw: ROLE_ICON.fw, me: ROLE_ICON.me, regulatory: IconShield };
/** 여러 줄 입력에서 Ctrl(⌘) + Enter 로 보낸다. 한글을 조합하는 중에는 보내지 않는다 */
const sendKey = (go: () => void) => (e: KeyboardEvent) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey) && !e.nativeEvent.isComposing) { e.preventDefault(); go(); } };

/** 기준 문장 아래 한 줄: (갈래) · 같은 지적이 되풀이된 횟수 · 나온 과제 · 날짜 */
function RuleText({ r, projects, field = false }: { r: Rule; projects: Project[]; field?: boolean }) {
  const from = projects.find((p) => p.project_id === r.source_project_id);
  const n = r.evidence_count ?? 1;
  return (
    <div className="min-w-0 flex-1">
      <p>{r.rule_text}</p>
      <small><Dots items={[field && ruleLabel(r.domain), n > 1 && `같은 지적 ${n}번`, from && <ProjectTag id={from.project_id} name={from.project_name} />, fmtDay(r.created_at)]} /></small>
    </div>
  );
}

/** 줄을 펼쳐 고친다. 왼쪽 끝은 이 기준을 내리는 일, 오른쪽 끝은 저장 */
function RuleForm({ r, busy, onSave, onStop, onRemove, onClose }: {
  r: Rule; busy: boolean; onSave: (body: { domain: string; rule_text: string }) => void; onStop: () => void; onRemove: () => void; onClose: () => void;
}) {
  const [text, setText] = useState(r.rule_text);
  const [domain, setDomain] = useState<RuleField>(ruleField(r.domain));
  const same = text.trim() === r.rule_text && domain === ruleField(r.domain);
  const save = () => { if (text.trim() && !same && !busy) onSave({ domain, rule_text: text.trim() }); };
  return (
    <form className="rule-form" onSubmit={(e) => { e.preventDefault(); save(); }}
      onKeyDown={(e) => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); onClose(); } }}>
      <textarea className="input" rows={2} autoFocus aria-label="기준 내용" value={text} onChange={(e) => setText(e.target.value)} onKeyDown={sendKey(save)} />
      <SegChoice label="갈래" size="sm" wrap value={domain} onChange={setDomain} items={RULE_FIELDS.map((f) => ({ ...f }))} />
      <div className="roster-end">
        <button type="button" className="btn-quiet" disabled={busy} onClick={onStop}>{r.status === "approved" ? "적용 중지" : "보관"}</button>
        <button type="button" className="btn-quiet" disabled={busy} onClick={onRemove}>삭제</button>
        <span><button type="button" className="btn-ghost" onClick={onClose}>닫기</button><button type="submit" className="btn-primary" disabled={busy || same || !text.trim()}>저장</button></span>
      </div>
    </form>
  );
}

/** 누구나 새 기준을 제안한다. 결과는 단추 옆에 바로 적는다 */
function Propose({ projects, onSent }: { projects: Project[]; onSent: (r: Rule & { created?: boolean }) => void }) {
  const { can } = useAuth();
  const [text, setText] = useState("");
  const [domain, setDomain] = useState<RuleField>("general");
  const [from, setFrom] = useState("");
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState<{ text: string; bad?: boolean } | null>(null);
  const send = async (e?: FormEvent) => {
    e?.preventDefault();
    if (!text.trim() || busy) return;
    setBusy(true); setSaid(null);
    try {
      const r = await api.addRule(domain, text.trim(), from) as Rule & { created?: boolean };
      // 서버는 비슷한 기준이 있으면 새로 만들지 않고 그 기준의 근거 수를 올린다
      setSaid({ text: r.created === false ? "비슷한 기준이 이미 있어 그 기준에 근거를 하나 더했습니다." : can("manage_rules") ? "제안에 올렸습니다. 확정하면 기준이 됩니다." : "제안했습니다. 팀장이 확정하면 기준이 됩니다." });
      setText(""); onSent(r);
    } catch (x: any) { setSaid({ text: x.message, bad: true }); } finally { setBusy(false); }
  };
  return (
    <form className="rule-new" onSubmit={send}>
      <label className="compose-h" htmlFor="rule-text">새 기준 제안</label>
      <textarea id="rule-text" className="input" rows={2} placeholder="예: 전극 표면 온도는 42 °C를 넘기지 않는다" value={text}
        onChange={(e) => { setText(e.target.value); if (said) setSaid(null); }} onKeyDown={sendKey(() => void send())} />
      <div className="rule-new-pick">
        <select className="input" aria-label="갈래" value={domain} onChange={(e) => setDomain(e.target.value as RuleField)}>{RULE_FIELDS.map((f) => <option key={f.id} value={f.id}>{f.label}</option>)}</select>
        <select className="input" aria-label="이 기준이 나온 과제" value={from} onChange={(e) => setFrom(e.target.value)}>
          <option value="">나온 과제 (선택)</option>
          {projects.map((p) => <option key={p.project_id} value={p.project_id}>{p.project_name}</option>)}
        </select>
      </div>
      <div className="rule-new-end">
        <p role={said?.bad ? "alert" : "status"} data-bad={said?.bad || undefined}>{said ? said.text : "팀장이 확정하면 다음 AI 분석부터 지킵니다."}</p>
        <button type="submit" className="btn-ghost" disabled={!text.trim() || busy}>{busy ? "보내는 중" : "제안하기"}</button>
      </div>
    </form>
  );
}

export default function DesignRules({ tick, projects, toast }: { tick: number; projects: Project[]; toast: Toast }) {
  const { can } = useAuth();
  const mobile = useIsMobile();
  const lead = can("manage_rules");
  const [rules, setRules] = useState<Rule[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [field, setField] = useState<RuleField | "">("");
  const [open, setOpen] = useState("");
  const [busy, setBusy] = useState("");
  const [fresh, setFresh] = useState("");
  const flip = useFlip<HTMLDivElement>();
  const opener = useRef<HTMLButtonElement | null>(null);

  const load = useCallback((before?: () => void) => api.rules()
    .then((r) => { before?.(); setRules(Array.isArray(r) ? r : []); setFailed(false); }).catch(() => setFailed(true)), []);
  useEffect(() => { void load(); }, [load, tick]);
  useEffect(() => { if (!fresh) return; const id = window.setTimeout(() => setFresh(""), 1200); return () => window.clearTimeout(id); }, [fresh]);

  /** 누른 일이 끝나면 줄이 새 자리로 미끄러지고 그 줄이 잠깐 밝아진다. 누르던 단추가 사라지면 초점은 다음 제안이나 그 줄로 간다 */
  const act = async (r: Rule, run: () => Promise<unknown>, ok: string) => {
    setBusy(r.rule_id);
    try {
      await run(); await load(flip.capture); setOpen(""); setFresh(r.rule_id); toast(ok, "ok");
      window.setTimeout(() => {
        const root = flip.ref.current, now = document.activeElement;
        if (!root || (now && now !== document.body && now.isConnected && !now.closest("[inert]"))) return;
        (root.querySelector<HTMLElement>(".rule-wait .rule-acts > .btn-ghost") ?? root.querySelector<HTMLElement>(`[data-flip="${r.rule_id}"] [aria-expanded]`))?.focus({ preventScroll: true });
      }, 260);
    } catch (e: any) { toast(e.message, "err"); } finally { setBusy(""); }
  };
  const approve = (r: Rule) => act(r, () => api.approveRule(r.rule_id), r.status === "archived" ? "다시 쓰는 기준으로 돌렸습니다." : "팀 기준으로 확정했습니다. 다음 AI 분석부터 지킵니다.");
  const stop = (r: Rule) => act(r, () => api.rejectRule(r.rule_id), r.status === "approved" ? "적용을 멈추고 보관했습니다." : "제안을 보관했습니다.");
  const remove = async (r: Rule) => {
    if (await ask({ title: "이 기준을 완전히 삭제할까요?", body: r.rule_text, ok: "삭제", danger: true })) void act(r, () => api.deleteRule(r.rule_id), "삭제했습니다.");
  };
  const close = () => { setOpen(""); requestAnimationFrame(() => opener.current?.focus()); };

  if (!rules) return failed
    ? <section className="card"><Empty art="offline" title="기준을 불러오지 못했습니다" action={<button type="button" className="btn-ghost" onClick={() => void load()}>다시 불러오기</button>}>잠시 뒤 다시 시도하세요.</Empty></section>
    : <section className="card" role="status" aria-label="기준을 불러오는 중입니다"><SkeletonRows rows={6} cols={[6, 24, 8]} /></section>;

  const { waiting, groups, total, kept } = shelveRules(rules);
  const shown = groups.filter((g) => g.rules.length > 0 && (!field || g.id === field));
  const pick = (v: RuleField | "") => { flip.capture(); setField(v); };
  const row = (r: Rule, where: "live" | "waiting") => (
    <li key={r.rule_id} className={`rule ${fresh === r.rule_id ? "is-changed" : ""}`} data-flip={r.rule_id} data-fresh={fresh === r.rule_id || undefined} data-open={open === r.rule_id || undefined}>
      <div className="rule-row">
        <RuleText r={r} projects={projects} field={where === "waiting"} />
        {lead && (
          <div className="rule-acts">
            {where === "waiting" && <button type="button" className="btn-ghost" disabled={!!busy} onClick={() => void approve(r)}>{busy === r.rule_id ? "확정 중" : "확정"}</button>}
            <button type="button" className="btn-quiet is-icon" title="고치기" aria-label={`${r.rule_text} 고치기`} aria-expanded={open === r.rule_id} aria-controls={`rule-${r.rule_id}`}
              onClick={(e) => { opener.current = e.currentTarget; setOpen(open === r.rule_id ? "" : r.rule_id); }}><IconEdit /></button>
          </div>
        )}
      </div>
      {lead && (
        <Fold open={open === r.rule_id} id={`rule-${r.rule_id}`} lazy>
          <RuleForm r={r} busy={busy === r.rule_id} onClose={close} onStop={() => void stop(r)} onRemove={() => void remove(r)}
            onSave={(body) => void act(r, () => api.editRule(r.rule_id, body), "기준을 고쳤습니다.")} />
        </Fold>
      )}
    </li>
  );

  return (
    <div className="rules" ref={flip.ref} data-ask={(lead && waiting.length > 0) || undefined}>
      <section className="card" aria-labelledby="rules-h">
        <div className="sec-h">
          <h2 id="rules-h">팀 기준</h2><span className="sec-n num">{total}</span>
          {total > 0 && (
            <div className="sec-acts">
              {mobile ? (
                <select className="input" aria-label="볼 갈래" value={field} onChange={(e) => pick(e.target.value as RuleField | "")}>
                  <option value="">전체 갈래</option>
                  {groups.filter((g) => g.rules.length > 0).map((g) => <option key={g.id} value={g.id}>{g.label} {g.rules.length}</option>)}
                </select>
              ) : (
                <SegChoice label="볼 갈래" size="sm" value={field} onChange={pick}
                  items={[{ id: "" as const, label: "전체" }, ...groups.map((g) => ({ id: g.id, label: g.label, badge: <span className="num font-normal text-fg-muted">{g.rules.length}</span>, disabled: g.rules.length === 0 }))]} />
              )}
            </div>
          )}
        </div>
        {total === 0 ? <Empty art="track" compact title="아직 확정한 기준이 없습니다">{lead ? "제안을 확정하면 여기에 쌓이고, AI가 분석하고 검토할 때 지킵니다." : "기준을 제안하면 팀장이 확정합니다."}</Empty>
          : shown.map((g) => (
            <section key={g.id} className="rule-group" aria-labelledby={`rules-${g.id}`}>
              <h3 id={`rules-${g.id}`}><KindMark icon={FIELD_ICON[g.id]} size={28} />{g.label}</h3>
              <ul>{g.rules.map((r) => row(r, "live"))}</ul>
            </section>
          ))}
        {lead && kept.length > 0 && (
          <Disclosure className="rule-kept" summary={<>보관한 기준 <span className="num">{kept.length}</span></>} lazy>
            <ul>{kept.map((r) => (
              <li key={r.rule_id} className="rule"><div className="rule-row"><RuleText r={r} projects={projects} field />
                <div className="rule-acts"><button type="button" className="btn-quiet" disabled={!!busy} onClick={() => void approve(r)}>다시 쓰기</button></div></div></li>
            ))}</ul>
          </Disclosure>
        )}
      </section>

      <aside className="card" aria-labelledby="rules-wait">
        <div className="sec-h"><h2 id="rules-wait">제안</h2>{waiting.length > 0 && <span className="sec-n num">{waiting.length}</span>}</div>
        {waiting.length > 0 ? <ul className="rule-wait">{waiting.map((r) => row(r, "waiting"))}</ul> : <p className="rule-none">확정을 기다리는 제안이 없습니다.</p>}
        {can("propose_rules") && <Propose projects={projects} onSent={(r) => void load(flip.capture).then(() => setFresh(r.rule_id))} />}
      </aside>
    </div>
  );
}
