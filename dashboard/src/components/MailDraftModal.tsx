// Engine 2.8 / Platform 1.19 · 이카운트(ECOUNT) 회사 메일: AI 초안 · 임시보관함 저장 · 확인 후 발송
// 4.30.0 (ADR 050): 계정 · 서명 · 주소록을 맞추는 일은 「내 설정」에 두고, 이 창은 쓰고 보내는 일만 한다. 급할 때를 위한 주소 · 비밀번호 칸만 남긴다.
//  AI 가 초안을 쓰는 동안에는 AI 한 줄이 있던 자리에 진행 상태가 서고, 실패하면 그 자리에 까닭과 다시 쓰기가 남는다.
import { useEffect, useRef, useState, type FormEvent } from "react";
import { Send } from "lucide-react";
import { IconDownload, IconFiles } from "./icons/AxIcons";
import { OpticalPrism } from "./fx";
import { api, ApiError, type MailAccount, type MailAttachment, type MailCheck, type MailDraft, type MailPerson } from "../api/client";
import { type Ask, ask } from "../lib/ask";
import { sizeText } from "../lib/library";
import { addressOf, externalOf, splitRecipients } from "../lib/recipients";
import { useLinger } from "../hooks/useLinger";
import AiPulseBanner from "./AiPulseBanner";
import { LoadFail } from "./LoadState";
import { Fold, SkeletonRows } from "./motion";
import RecipientInput, { type RecipientHandle } from "./RecipientInput";
import { SheetDialog, useSheet } from "./SheetDialog";
import { Word } from "./ui";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;

export interface MailDraftInit {
  context_type?: string;
  context_id?: string;
  instruction?: string;
  to_addrs?: string;
  /** 4.20.0: 같은 이름이 여럿이라 고르지 않은 받는 사람. 목록을 열어 사람이 고른다 */
  to_query?: string;
  // Platform 4.3.0: 고객 약속 초안. 서버가 실행 직전 권한 · 회차 · 상태 버전을 다시 확인하고 회차당 1건만 만든다
  project_id?: string;
  commitment_id?: string;
  action_key?: string;
  state_version?: string;
}

export default function MailDraftModal({ open, init, onClose, toast }: { open: boolean; init: MailDraftInit | null; onClose: () => void; toast: Toast }) {
  return open ? <MailDialog init={init} onClose={onClose} toast={toast} /> : null;
}

function MailDialog({ init, onClose, toast }: { init: MailDraftInit | null; onClose: () => void; toast: Toast }) {
  const sheet = useSheet(onClose);
  const [account, setAccount] = useState<MailAccount | null>(null);
  const [unread, setUnread] = useState(""); // 메일 연결을 확인하지 못한 까닭
  const [link, setLink] = useState(false);
  const [mailEmail, setMailEmail] = useState("");
  const [password, setPassword] = useState("");
  const [authErr, setAuthErr] = useState("");
  const [draft, setDraft] = useState<MailDraft | null>(null);
  const [toAddrs, setToAddrs] = useState(init?.to_addrs || "");
  const [ccAddrs, setCcAddrs] = useState("");
  const [subject, setSubject] = useState("");
  const [bodyText, setBodyText] = useState("");
  const [instruction, setInstruction] = useState(init?.instruction || "");
  const [busy, setBusy] = useState<"" | "write" | "link" | "files" | "save" | "send">(init ? "write" : "");
  const [since, setSince] = useState(() => Date.now());
  const [failed, setFailed] = useState("");
  const writing = useLinger(busy === "write", failed ? "" : "done"); // 다 쓰면 프리즘이 합쳐지는 동안만 그 자리에 남는다. 받은 글은 아래에 바로 보인다
  const [more, setMore] = useState(false);
  const [people, setPeople] = useState<Map<string, MailPerson>>(new Map());
  const [domains, setDomains] = useState<string[]>([]);
  const [syncing, setSyncing] = useState(false);
  const [syncCount, setSyncCount] = useState(0);
  const toRef = useRef<RecipientHandle>(null);
  const ccRef = useRef<RecipientHandle>(null);

  /** AI 초안. 처음에는 넘겨받은 요청으로, 다음부터는 지금 칸에 적힌 요청과 받는 사람으로 쓴다 */
  const write = async (again: boolean) => {
    setBusy("write"); setSince(Date.now()); setFailed("");
    try {
      const d = await api.generateMailDraft({
        context_type: init?.context_type || "general", context_id: init?.context_id || "",
        instruction: again ? instruction : init?.instruction || "", to_addrs: again ? toAddrs : init?.to_addrs || "", cc_addrs: again ? ccAddrs : undefined,
        project_id: init?.project_id, commitment_id: init?.commitment_id, action_key: init?.action_key, state_version: init?.state_version,
        regenerate: again && init?.context_type === "commitment" ? true : undefined,
      });
      setDraft(d);
      setSubject(d.subject ?? ""); setBodyText(d.body_text ?? "");
      if (!draft) { setToAddrs((v) => d.to_addrs || v); setCcAddrs((v) => d.cc_addrs || v); }
      if (again) toast("메일 초안을 새로 작성했습니다.", "ok");
    } catch (e: any) { setFailed(e.message || "응답이 없습니다."); } finally { setBusy(""); }
  };

  const readAccount = () => api.mailAccount().then((acc) => { setAccount(acc); setMailEmail(acc.mail_email || ""); setUnread(""); }).catch((e) => setUnread(e.message));
  useEffect(() => {
    void readAccount();
    if (init) void write(false);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const saveAccount = async (e: FormEvent) => {
    e.preventDefault();
    if (!mailEmail.includes("@")) { setAuthErr("회사 메일 주소를 입력해 주세요."); return; }
    setBusy("link"); setAuthErr("");
    try {
      setAccount(await api.saveMailAccount({ mail_email: mailEmail, password, verify: true }));
      setPassword(""); setLink(false);
      toast("회사 메일을 연결했습니다.", "ok");
      api.syncMailContacts().then(() => setSyncCount((n) => n + 1)).catch(() => undefined); // 연결되면 주소록도 함께 가져온다
    } catch (x: any) { setAuthErr(x.message || "연결하지 못했습니다."); } finally { setBusy(""); }
  };

  /** 저장해 둔 비밀번호로 다시 로그인해 본다 (서버 점검 · 잠금 해제 뒤) */
  const recheck = async () => {
    setBusy("link");
    try { await api.testMailAccount(); setAccount(await api.mailAccount()); }
    catch (x: any) { toast(x.message, "err"); } finally { setBusy(""); }
  };

  const syncContactsNow = async () => {
    setSyncing(true);
    try {
      const r = await api.syncMailContacts();
      setSyncCount((n) => n + 1);
      toast(r.ok ? `주소록 ${r.total_contacts}명을 가져왔습니다.` : `팀원 주소록만 반영했습니다. ${r.error}`, r.ok ? "ok" : "info");
    } catch (e: any) { toast(e.message, "err"); } finally { setSyncing(false); }
  };
  const learnPeople = (list: MailPerson[], org: string[]) => {
    setPeople((m) => new Map([...m, ...list.map((p) => [p.email, p] as const)]));
    setDomains(org);
  };

  const syncEdits = async (id: string, to = toAddrs, cc = ccAddrs): Promise<MailDraft> => {
    const updated = await api.updateMailDraft(id, { to_addrs: to, cc_addrs: cc, subject, body_text: bodyText });
    setDraft(updated);
    return updated;
  };

  /** 쓰다 만 주소를 정리한다. 확인되지 않은 이름이 있으면 그 칸으로 돌아가고 null */
  const settleRecipients = (): { to: string; cc: string } | null => {
    const to = toRef.current?.settle() ?? { value: toAddrs, ok: true };
    if (!to.ok) return null;
    const cc = ccRef.current?.settle() ?? { value: ccAddrs, ok: true };
    return cc.ok ? { to: to.value, cc: cc.value } : null;
  };

  const saveToImap = async () => {
    const who = settleRecipients();
    if (!who || !draft) return;
    setBusy("save");
    try {
      await syncEdits(draft.id, who.to, who.cc);
      const res = await api.saveMailDraftImap(draft.id);
      setDraft(res);
      toast(`회사 메일 「${res.imap_folder || "임시보관함"}」에 저장했습니다.`, "ok");
    } catch (e: any) { toast(e.message, "err"); } finally { setBusy(""); }
  };

  // 1.21: 첨부 제외 · 교체. 본문의 「세부 자료(N건)」 한 줄만 서버가 새 건수로 고치고, 수신자 · 제목 · 본문은 유지한다
  const setAttachments = async (next: MailAttachment[]) => {
    if (!draft) return;
    setBusy("files");
    try {
      const updated = await api.updateMailDraft(draft.id, {
        to_addrs: toAddrs, cc_addrs: ccAddrs, subject, body_text: bodyText,
        attachment_ids: next.map((a) => a.file_id || a.path),
      });
      setDraft(updated);
      setBodyText(updated.body_text ?? bodyText);
    } catch (e: any) { toast(e.message, "err"); } finally { setBusy(""); }
  };
  const attached = draft?.attachments ?? [];
  const blocked = attached.filter((a) => !a.sendable);
  const addable = (draft?.collected_files ?? []).filter((c) => c.sendable && !attached.some((a) => a.path === c.path));

  const sendNow = async () => {
    const who = settleRecipients();
    if (!who || !draft) return;
    if (!who.to.trim()) { toast("받는 사람을 넣어 주세요.", "err"); return; }
    // 최종 확인 화면 = 실제 발송 내용 (받는 사람 · 참조 · 제목 · 첨부 이름)
    const names = attached.map((a) => a.name);
    const named = (v: string) => splitRecipients(v).map((t) => { const a = addressOf(t), n = people.get(a)?.name; return n ? `${n} <${a}>` : t; });
    const outside = externalOf(splitRecipients(`${who.to},${who.cc}`).map(addressOf), domains,
      new Set([...people.values()].filter((p) => p.member).map((p) => p.email)));
    const facts: Ask["facts"] = [["받는 사람", named(who.to).join(", ")]];
    if (who.cc.trim()) facts.push(["참조", named(who.cc).join(", ")]);
    if (outside.length) facts.push([`외부 ${outside.length}명`, outside.join(", "), "warn"]);
    facts.push(["제목", subject || "제목 없음"], [`첨부 ${names.length}건`, names.join(", ") || "없음"]);
    // 4.97.0 (단위 19): 팀 한정 자료(공유 사본)는 지금 받는 사람 · 첨부로 확인표를 다시 받아 범위 밖 사람을 보인다. 보내지 않는다
    let check: MailCheck | null = null;
    if (draft.scope) {
      setBusy("send");
      try { await syncEdits(draft.id, who.to, who.cc); check = await api.mailDraftCheck(draft.id); }
      catch (e: any) { toast(e.message, "err"); setBusy(""); return; }
      setBusy("");
      if (check.blocked.length) { toast(check.blocked[0].text, "err"); return; }
      facts.push(["공개 범위", `${draft.scope.source} · ${draft.scope.label}`, check.outside.length ? "warn" : undefined]);
      if (check.outside.length) facts.push([`범위 밖 ${check.outside.length}명`, check.outside.map((r) => `${r.name ? `${r.name} ` : ""}${r.address}(${r.label})`).join(", "), "warn"]);
    }
    if (!(await ask({ title: check?.need_ack ? "팀 한정 자료를 범위 밖 사람에게도 보낼까요?" : "이 내용으로 회사 메일을 보낼까요?", facts, ok: "메일 보내기",
      body: check?.need_ack ? `${check.summary} 첨부를 빼려면 닫고 첨부 목록에서 「빼기」를 누르세요.` : undefined }))) return;
    setBusy("send");
    try {
      const cur = await syncEdits(draft.id, who.to, who.cc);
      let opts: { resend_unknown?: boolean; confirm_inactive?: boolean; scope_ack?: string } = check?.need_ack ? { scope_ack: check.fingerprint } : {};
      for (;;) {
        try {
          const res = await api.sendMailDraft(cur.id ?? draft.id, true, names, opts);
          const n = res.attachments?.length ?? names.length;
          toast(res.confirmed_from_sent ? "보낸편지함에서 앞선 발송을 찾았습니다. 다시 보내지 않았습니다."
            : `회사 메일을 보냈습니다.${n ? ` 첨부 ${n}건,` : ""} 보낸편지함에도 남습니다.`, "ok");
          sheet.close();
          return;
        } catch (e: any) {
          const d = e instanceof ApiError && e.status === 409 && e.detail && typeof e.detail === "object" ? e.detail : null;
          // 4.73.0 (COL-01): 비활성 팀원 주소 · 결과를 모르는 앞선 발송은 사람에게 확인받은 뒤에만 다시 보낸다
          if (d?.code === "inactive_recipients" && !opts.confirm_inactive) {
            if (!(await ask({ title: "비활성으로 바뀐 팀원 주소가 있습니다", facts: [["주소", (d.addresses as string[]).join(", "), "warn"]],
              body: "퇴사 · 정지 · 이동한 팀원일 수 있습니다. 그래도 이 주소로 보낼까요?", ok: "그래도 보내기", no: "주소 고치기" }))) return;
            opts = { ...opts, confirm_inactive: true };
            continue;
          }
          if (d?.code === "scope_ack" || d?.code === "scope_blocked") { // 확인한 뒤 받는 사람 · 첨부 · 사본이 바뀌었다. 보내지 않았다
            toast(String(d.message), "err");
            return;
          }
          if (d?.code === "send_unknown") {
            api.updateMailDraft(draft.id, {}).then(setDraft).catch(() => undefined);
            if (opts.resend_unknown || !(await ask({ title: "앞선 발송이 도착했는지 확인하지 못했습니다", body: String(d.message),
              ok: "도착하지 않았음을 확인, 다시 보내기", no: "나중에 확인", danger: true }))) { toast(String(d.message), "info"); return; }
            opts = { ...opts, resend_unknown: true };
            continue;
          }
          throw e;
        }
      }
    } catch (e: any) {
      // 서버 대조 결과로 첨부 상태를 다시 불러온다 (발송하지 않음)
      if (e instanceof ApiError && e.status === 409) api.updateMailDraft(draft.id, {}).then(setDraft).catch(() => undefined);
      toast(e.message, "err");
    } finally { setBusy(""); }
  };

  const first = busy === "write" && !draft;
  const off = !!busy || !draft;
  const row = (a: MailAttachment, act: string, run: () => void) => (
    <li key={a.path}>
      <IconFiles className="h-4 w-4" />
      <p><span>{a.name}</span>{a.sendable ? a.size > 0 && <small>{sizeText(a.size)}</small> : <Word tone="danger" shape="stop">{a.reason_label || "보낼 수 없음"}</Word>}</p>
      <button type="button" className="btn-quiet" disabled={!!busy} aria-label={`${a.name} ${act}`} onClick={run}>{act}</button>
    </li>
  );

  return (
    <SheetDialog sheet={sheet} title="회사 메일" kicker={account?.verified && account.mail_email ? `보내는 주소 ${account.mail_email}` : undefined} width={720}
      locked={busy === "send" || busy === "save"}
      note={unread ? "메일 연결을 확인하면 보낼 수 있습니다" : account && !account.configured ? "회사 메일을 연결하면 보낼 수 있습니다" : blocked.length ? `보낼 수 없는 첨부 ${blocked.length}건을 빼면 보낼 수 있습니다` : "보내기 전에 받는 사람과 첨부를 다시 보여 드립니다"}
      footer={<>
        <button type="button" className="btn-ghost" disabled={busy === "send" || busy === "save"} onClick={sheet.close}>닫기</button>
        <button type="button" className="btn-ghost" disabled={off || !account?.verified} onClick={() => void saveToImap()}><IconDownload className="h-4 w-4" />{busy === "save" ? "저장 중" : "임시보관함에 저장"}</button>
        <button type="button" className={link ? "btn-ghost" : "btn-primary"} disabled={off || !account?.configured || blocked.length > 0} onClick={() => void sendNow()}><Send className="h-4 w-4" aria-hidden />{busy === "send" ? "보내는 중" : "확인 후 발송"}</button>
      </>}>
      {/* 3.5.0: 계정 · 서명 · 주소록은 「내 설정」에서 미리 맞춰 두는 것이 기본. 여기서는 급할 때만 연결한다 */}
      {unread && <LoadFail word="메일 연결을 확인하지 못했습니다" retry={readAccount}>{unread}</LoadFail>}
      {account && !account.verified && (
        <div className="win-lead" data-open={link || undefined}>
          <p>{account.configured && account.last_test_ok === false ? <><Word tone="warn" shape="warn">연결 확인 실패</Word><span>{account.last_error}</span></>
            : <><Word tone="muted" shape="idle">연결 전</Word><span>계정, 서명, 주소록을 「내 설정」에서 한 번 맞추면 다음부터 바로 씁니다</span></>}</p>
          {account.configured && account.last_test_ok === false && !link && <button type="button" className="btn-quiet" disabled={!!busy} onClick={() => void recheck()}>{busy === "link" ? "확인 중" : "다시 확인"}</button>}
          <button type="button" className="btn-quiet" aria-expanded={link} onClick={() => { setLink(!link); setAuthErr(""); }}>{link ? "접기" : account.configured ? "비밀번호 다시 넣기" : "여기서 바로 연결"}</button>
          <button type="button" className="btn-ghost" onClick={() => { onClose(); location.hash = "settings"; }}>내 설정 열기</button>
        </div>
      )}
      <Fold open={link && !account?.verified} lazy>
        <form className="win-form win-inset" onSubmit={(e) => void saveAccount(e)}>
          <label><span className="label">회사 메일 주소</span>
            <input className="input" type="email" autoComplete="email" value={mailEmail} onChange={(e) => setMailEmail(e.target.value)} placeholder="name@company.example" /></label>
          <label><span className="label">비밀번호<span>암호화해 보관합니다</span></span>
            <input className="input" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} placeholder="메일 또는 앱 비밀번호" /></label>
          <div className="wide flex flex-wrap items-center justify-between gap-2">
            <p role="alert">{authErr && <Word tone="danger" shape="stop">{authErr}</Word>}</p>
            <button className="btn-primary" disabled={!!busy || !password}>{busy === "link" ? "확인 중" : "연결"}</button>
          </div>
        </form>
      </Fold>

      <div className="win-form">
        <div className="wide">
          {writing.value
            ? <AiPulseBanner since={since} done={!!writing.end} title={writing.end ? "초안을 다 썼습니다" : draft ? "초안을 다시 쓰고 있습니다" : "메일 초안을 쓰고 있습니다"} detail={instruction.trim() || "연결된 과제와 업무 내용을 읽는 중입니다."} />
            : <form className="optical-bar flex h-12 items-center gap-2.5 pl-3.5 pr-1.5" onSubmit={(e) => { e.preventDefault(); void write(true); }}>
              <OpticalPrism size={18} className="shrink-0 text-accent-icon" />
              <input className="h-full min-w-0 flex-1 bg-transparent text-sm text-fg-strong outline-none placeholder:text-fg-subtle" value={instruction} onChange={(e) => setInstruction(e.target.value)}
                aria-label="AI에게 메일 내용 알려 주기" placeholder="예: 조금 더 정중하게, 화요일까지 회신 요청" />
              <button className="optical-push inline-flex h-9 w-9 shrink-0 items-center justify-center" aria-label={draft ? "초안 다시 쓰기" : "초안 쓰기"} title={draft ? "초안 다시 쓰기" : "초안 쓰기"}><Send className="h-4 w-4" aria-hidden /></button>
            </form>}
          {failed && <p role="alert" className="win-fail"><Word tone="danger" shape="stop">초안을 쓰지 못했습니다</Word><span>{failed}</span><button type="button" className="btn-quiet" onClick={() => void write(!!draft)}>다시 쓰기</button></p>}
        </div>
        {first ? <div className="wide"><SkeletonRows rows={5} cols={[30, 70]} /></div> : <>
          <div className="wide"><RecipientInput ref={toRef} label="받는 사람" value={toAddrs} onChange={setToAddrs} otherLabel="참조" otherValue={ccAddrs} onOtherChange={setCcAddrs}
            startQuery={init?.to_query} placeholder="이름이나 메일 주소" people={people} onPeople={learnPeople}
            onSync={account?.verified ? syncContactsNow : undefined} syncing={syncing} synced={syncCount} /></div>
          <div className="wide"><RecipientInput ref={ccRef} label="참조" optional value={ccAddrs} onChange={setCcAddrs} otherLabel="받는 사람" otherValue={toAddrs} onOtherChange={setToAddrs}
            placeholder="이름이나 메일 주소" people={people} onPeople={learnPeople}
            onSync={account?.verified ? syncContactsNow : undefined} syncing={syncing} synced={syncCount} /></div>
          <label className="wide"><span className="label">제목</span>
            <input className="input" disabled={busy === "write"} value={subject} onChange={(e) => setSubject(e.target.value)} /></label>
          <label className="wide"><span className="label">본문</span>
            <textarea className="input min-h-[14rem] leading-relaxed" disabled={busy === "write"} value={bodyText} onChange={(e) => setBodyText(e.target.value)} /></label>
          {draft?.scope && (
            <p className="wide text-t5 text-fg-secondary"><Word tone="warn" shape="warn">팀 한정</Word> {draft.scope.source} · {draft.scope.label}.
              {" "}보내기 전에 받는 사람이 이 범위 안인지 다시 확인합니다{draft.scope.private ? ". 비공개 과제라 참여한 팀원에게만 보낼 수 있습니다" : ""}.</p>
          )}
          {(attached.length > 0 || addable.length > 0) && (
            <div className="wide">
              <div className="flex min-h-[2.4rem] items-center justify-between gap-2"><span className="label !mb-0">첨부<span>{attached.length ? `${attached.length}건` : "없음"}</span></span>
                {addable.length > 0 && <button type="button" className="btn-quiet" aria-expanded={more} onClick={() => setMore(!more)}>{more ? "모은 자료 접기" : `모은 자료 ${addable.length}건 더 보기`}</button>}</div>
              {attached.length > 0 && <ul className="win-files">{attached.map((a) => row(a, "빼기", () => void setAttachments(attached.filter((x) => x.path !== a.path))))}</ul>}
              <Fold open={more && addable.length > 0} lazy><ul className="win-files" data-more>{addable.map((c) => row(c, "넣기", () => void setAttachments([...attached, c])))}</ul></Fold>
            </div>
          )}
        </>}
      </div>
    </SheetDialog>
  );
}
