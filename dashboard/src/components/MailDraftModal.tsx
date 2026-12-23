// Engine 2.8 / Platform 1.19 · 이카운트(ECOUNT) 회사 메일 AI 초안 · 임시보관함 저장 · 확인 후 발송 모달
import { useEffect, useRef, useState } from "react";
import { Paperclip, Send, X } from "lucide-react";
import { IconApprove, IconDownload, IconLock, IconMail, IconRefresh, IconSettings, IconUpload } from "./icons/AxIcons";
import { OpticalPrism } from "./fx";
import { api, ApiError, type MailAccount, type MailAttachment, type MailContact, type MailDraft, type MailPerson } from "../api/client";
import { useDialogFocus } from "../hooks/useDialogFocus";
import { addressOf, externalOf, splitRecipients } from "../lib/recipients";
import RecipientInput, { type RecipientHandle } from "./RecipientInput";
import { type Ask, ask } from "../lib/ask";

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

export default function MailDraftModal({
  open,
  init,
  onClose,
  toast,
}: {
  open: boolean;
  init: MailDraftInit | null;
  onClose: () => void;
  toast: (t: string, tone?: "info" | "ok" | "err") => void;
}) {
  const [account, setAccount] = useState<MailAccount | null>(null);
  const [showSetup, setShowSetup] = useState(false);
  const [mailEmail, setMailEmail] = useState("");
  const [password, setPassword] = useState("");
  const [draft, setDraft] = useState<MailDraft | null>(null);
  const [toAddrs, setToAddrs] = useState("");
  const [ccAddrs, setCcAddrs] = useState("");
  const [subject, setSubject] = useState("");
  const [bodyText, setBodyText] = useState("");
  const [instruction, setInstruction] = useState("");
  const [busy, setBusy] = useState(false);
  const [testing, setTesting] = useState(false);
  const [contacts, setContacts] = useState<MailContact[]>([]);
  const [people, setPeople] = useState<Map<string, MailPerson>>(new Map());
  const [domains, setDomains] = useState<string[]>([]);
  const [syncCount, setSyncCount] = useState(0);
  const toRef = useRef<RecipientHandle>(null);
  const ccRef = useRef<RecipientHandle>(null);
  const [syncingContacts, setSyncingContacts] = useState(false);
  const [authErr, setAuthErr] = useState("");
  const [showCollected, setShowCollected] = useState(false);
  const dialogRef = useRef<HTMLDivElement>(null);
  useDialogFocus(dialogRef, { onEscape: () => { if (!busy) onClose(); } });
  const importRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!open) return;
    setAuthErr("");
    api.mailAccount().then((acc) => {
      setAccount(acc);
      setMailEmail(acc.mail_email || "");
      // 3.5.0: 연결 안 됐으면 설정 폼을 바로 펼치지 않고 「내 설정」 안내를 먼저 보여 준다
      setShowSetup(false);
    }).catch(() => undefined);
    api.mailContacts().then((r) => setContacts(r.items || [])).catch(() => undefined);

    if (init) {
      setInstruction(init.instruction || "");
      setBusy(true);
      api.generateMailDraft({
        context_type: init.context_type || "general",
        context_id: init.context_id || "",
        instruction: init.instruction || "",
        to_addrs: init.to_addrs || "",
        project_id: init.project_id, commitment_id: init.commitment_id,
        action_key: init.action_key, state_version: init.state_version,
      }).then((d) => {
        setDraft(d);
        setToAddrs(d.to_addrs);
        setCcAddrs(d.cc_addrs);
        setSubject(d.subject);
        setBodyText(d.body_text);
      }).catch((e: any) => toast(e.message, "err"))
        .finally(() => setBusy(false));
    }
  }, [open, init]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!open) return null;

  const saveAccount = async () => {
    if (!mailEmail.includes("@")) { toast("회사 메일 주소를 입력해 주세요.", "err"); return; }
    setBusy(true);
    setAuthErr("");
    try {
      const acc = await api.saveMailAccount({ mail_email: mailEmail, password, verify: true });
      setAccount(acc);
      setPassword("");
      toast("이카운트 IMAP · SMTP 실제 인증 및 암호화 저장을 완료했습니다.", "ok");
      setShowSetup(false);
      // 인증 성공 직후 백그라운드로 이카운트 주소록 자동 동기화
      api.syncMailContacts().then((r) => setContacts(r.items || [])).catch(() => undefined);
    } catch (e: any) {
      setAuthErr(e.message || "이카운트 인증 실패");
      toast(e.message, "err");
    } finally { setBusy(false); }
  };

  const syncContactsNow = async () => {
    setSyncingContacts(true);
    try {
      const r = await api.syncMailContacts();
      setContacts(r.items || []);
      setSyncCount((n) => n + 1);
      toast(r.ok ? `이카운트 주소록 ${r.total_contacts}명 동기화 완료` : `팀원 주소록 반영 (IMAP: ${r.error})`, r.ok ? "ok" : "info");
    } catch (e: any) { toast(e.message, "err"); } finally { setSyncingContacts(false); }
  };

  const handleImportFile = async (file: File) => {
    try {
      const text = await file.text();
      const r = await api.importMailContacts(text);
      setContacts(r.items || []);
      toast(`주소록 ${r.imported}건을 가져왔습니다.`, "ok");
    } catch (e: any) { toast(e.message, "err"); }
  };

  const learnPeople = (list: MailPerson[], org: string[]) => {
    setPeople((m) => new Map([...m, ...list.map((p) => [p.email, p] as const)]));
    setDomains(org);
  };

  const testAccount = async () => {
    setTesting(true);
    try {
      const r = await api.testMailAccount();
      toast(r.message, r.ok ? "ok" : "err");
      const acc = await api.mailAccount();
      setAccount(acc);
    } catch (e: any) { toast(e.message, "err"); } finally { setTesting(false); }
  };

  const regenerate = async () => {
    setBusy(true);
    try {
      const d = await api.generateMailDraft({
        context_type: init?.context_type || "general",
        context_id: init?.context_id || "",
        instruction,
        to_addrs: toAddrs,
        cc_addrs: ccAddrs,
        project_id: init?.project_id, commitment_id: init?.commitment_id,
        action_key: init?.action_key, state_version: init?.state_version,
        regenerate: init?.context_type === "commitment" ? true : undefined,
      });
      setDraft(d);
      setSubject(d.subject);
      setBodyText(d.body_text);
      toast("메일 초안을 새로 작성했습니다.", "ok");
    } catch (e: any) { toast(e.message, "err"); } finally { setBusy(false); }
  };

  const syncEdits = async (to = toAddrs, cc = ccAddrs): Promise<MailDraft | null> => {
    if (!draft) return null;
    const updated = await api.updateMailDraft(draft.id, {
      to_addrs: to, cc_addrs: cc, subject, body_text: bodyText,
    });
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
    if (!who) return;
    setBusy(true);
    try {
      const cur = await syncEdits(who.to, who.cc);
      if (!cur) return;
      const res = await api.saveMailDraftImap(cur.id);
      setDraft(res);
      toast(`이카운트 '${res.imap_folder || "임시보관함"}'에 초안을 저장했습니다.`, "ok");
    } catch (e: any) { toast(e.message, "err"); } finally { setBusy(false); }
  };

  // 1.21: 첨부 제외 · 교체. 본문의 「세부 자료(N건)」 한 줄만 서버가 새 건수로 고치고, 수신자 · 제목 · 본문은 유지한다
  const setAttachments = async (next: MailAttachment[]) => {
    if (!draft) return;
    setBusy(true);
    try {
      const updated = await api.updateMailDraft(draft.id, {
        to_addrs: toAddrs, cc_addrs: ccAddrs, subject, body_text: bodyText,
        attachment_ids: next.map((a) => a.file_id || a.path),
      });
      setDraft(updated);
      setBodyText(updated.body_text);
    } catch (e: any) { toast(e.message, "err"); } finally { setBusy(false); }
  };
  const attached = draft?.attachments ?? [];
  const blocked = attached.filter((a) => !a.sendable);
  const summary = draft?.attachment_summary;
  const addable = (draft?.collected_files ?? []).filter((c) => c.sendable && !attached.some((a) => a.path === c.path));

  const sendNow = async () => {
    const who = settleRecipients();
    if (!who) return;
    if (!who.to.trim()) { toast("받는 사람(To) 이메일을 입력해 주세요.", "err"); return; }
    if (blocked.length) {
      toast(`보낼 수 없는 첨부 ${blocked.length}건이 있습니다. 제외하거나 교체한 뒤 발송해 주세요.`, "err");
      return;
    }
    // 최종 확인 화면 = 실제 발송 내용 (받는 사람 · 참조 · 제목 · 첨부 이름)
    const names = attached.map((a) => a.name);
    const named = (v: string) => splitRecipients(v).map((t) => { const a = addressOf(t), n = people.get(a)?.name; return n ? `${n} <${a}>` : t; });
    const outside = externalOf(splitRecipients(`${who.to},${who.cc}`).map(addressOf), domains,
      new Set([...people.values()].filter((p) => p.member).map((p) => p.email)));
    const facts: Ask["facts"] = [["받는 사람", named(who.to).join(", ")]];
    if (who.cc.trim()) facts.push(["참조", named(who.cc).join(", ")]);
    if (outside.length) facts.push([`외부 ${outside.length}명`, outside.join(", "), "warn"]);
    facts.push(["제목", subject || "제목 없음"], [`첨부 ${names.length}건`, names.join(", ") || "없음"]);
    if (!(await ask({ title: "이 내용으로 회사 메일을 보낼까요?", facts, ok: "메일 보내기" }))) return;
    setBusy(true);
    try {
      const cur = await syncEdits(who.to, who.cc);
      if (!cur) return;
      const res = await api.sendMailDraft(cur.id, true, names);
      setDraft(res);
      toast(`회사 메일을 발송했습니다 (첨부 ${res.attachments.length}건 · 보낸편지함 자동 보관).`, "ok");
      onClose();
    } catch (e: any) {
      if (e instanceof ApiError && e.status === 409 && draft) {
        // 서버 대조 결과로 첨부 상태를 다시 불러온다 (발송하지 않음)
        api.updateMailDraft(draft.id, {}).then((d) => setDraft(d)).catch(() => undefined);
      }
      toast(e.message, "err");
    } finally { setBusy(false); }
  };

  return (
    <div
      className="scrim fixed inset-0 z-modal flex items-end justify-center bg-scrim/70 p-0 md:items-center md:p-6"
      onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}
    >
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-label="회사 메일 초안 및 발송"
        className="flex max-h-[92dvh] w-full flex-col overflow-hidden rounded-t-2xl border border-line-strong bg-surface shadow-e4 md:max-w-2xl md:rounded-2xl"
      >
        {/* 헤더 */}
        <div className="flex items-center gap-2.5 border-b border-line px-4 py-3.5">
          <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-brand/20 text-accent">
            <IconMail className="h-4 w-4" />
          </span>
          <div className="min-w-0 flex-1">
            <h2 className="text-base font-bold text-fg-strong">회사 메일 AI 초안 · 발송</h2>
            <p className="text-xs text-fg-muted">
              이카운트({account?.smtp_host || "wsmtp.ecount.com"}) · 무승인 자동 발송 차단 · 임시보관함 저장 지원
            </p>
          </div>
          <button
            type="button"
            onClick={() => setShowSetup((v) => !v)}
            className={`btn-ghost rounded-lg px-2.5 py-1 text-xs ${account?.verified ? "text-ok" : "text-warn"}`}
            title="메일 계정 설정"
          >
            <IconSettings className="h-3.5 w-3.5" />
            <span>{account?.verified ? "이카운트 인증됨" : "이카운트 연동 필요"}</span>
          </button>
          <button type="button" onClick={onClose} aria-label="닫기" className="touch-icon rounded-full text-fg-muted">
            <X className="h-5 w-5" />
          </button>
        </div>

        {/* 본문 */}
        <div className="min-h-0 flex-1 space-y-3 overflow-y-auto px-4 py-4">
          {/* 3.5.0: 계정 · 서명 · 주소록은 「내 설정」에서 미리 맞춰 두는 것이 기본. 여기서는 급할 때만 연결한다 */}
          {account && !account.verified && !showSetup && (
            <div className="flex flex-wrap items-center gap-2 rounded-xl border border-warn-icon/30 bg-warn-led/[0.05] px-3.5 py-2.5 text-xs text-fg-secondary">
              <span className="min-w-0 flex-1 break-keep">회사 메일이 아직 연결되지 않았습니다. 「내 설정」에서 계정 · 서명 · 주소록을 한 번 맞춰 두면 다음부터는 바로 씁니다.</span>
              <button type="button" className="btn-primary rounded-lg py-1 text-xs" onClick={() => { onClose(); location.hash = "settings"; }}>내 설정 열기</button>
              <button type="button" className="btn-ghost rounded-lg py-1 text-xs" onClick={() => setShowSetup(true)}>여기서 바로 연결</button>
            </div>
          )}
          {/* 메일 계정 암호화 연결 패널 */}
          {showSetup && (
            <div className="space-y-2.5 rounded-xl border border-accent-line/35 bg-canvas p-3.5 text-xs">
              <div className="flex items-center gap-1.5 font-semibold text-accent">
                <IconLock className="h-3.5 w-3.5" />
                <span>이카운트 회사 메일 연결 (비밀번호는 Fernet 암호화 보관)</span>
              </div>
              <div className="text-meta text-fg-muted">
                IMAP {account?.imap_host || "wmbox2.ecount.com"}:{account?.imap_port || 993} (SSL) · SMTP {account?.smtp_host || "wsmtp.ecount.com"}:{account?.smtp_port || 465} (SSL)
              </div>
              <div className="grid gap-2 sm:grid-cols-2">
                <input className="input rounded-lg text-xs" value={mailEmail} onChange={(e) => setMailEmail(e.target.value)} placeholder="jhhan@easytem.co.kr" />
                <input className="input rounded-lg text-xs" type="password" value={password} onChange={(e) => setPassword(e.target.value)} placeholder="메일 비밀번호 (또는 앱 비밀번호)" />
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <button type="button" className="btn-primary rounded-lg text-xs" disabled={busy} onClick={saveAccount}>
                  {busy ? "이카운트 인증 중…" : "연결 검증 후 저장"}
                </button>
                {account?.configured && (
                  <button type="button" className="btn-ghost rounded-lg text-xs" disabled={testing} onClick={testAccount}>
                    {testing ? "연결 확인 중…" : "다시 연결 확인"}
                  </button>
                )}
                {account?.verified && (
                  <button type="button" className="btn-ghost rounded-lg text-xs" disabled={syncingContacts} onClick={syncContactsNow}>
                    <IconRefresh className={`h-3.5 w-3.5 ${syncingContacts ? "animate-spin motion-reduce:animate-none" : ""}`} />
                    주소록 동기화 ({contacts.length})
                  </button>
                )}
                <button type="button" className="btn-ghost rounded-lg text-xs" onClick={() => importRef.current?.click()}>
                  <IconUpload className="h-3.5 w-3.5" />CSV/vCard 가져오기
                </button>
                <input ref={importRef} type="file" accept=".csv,.vcf,.txt" className="sr-only" onChange={(e) => {
                  const f = e.target.files?.[0];
                  if (f) handleImportFile(f);
                  e.target.value = "";
                }} />
                {account?.verified && <span className="inline-flex items-center gap-1 text-ok"><IconApprove className="h-3.5 w-3.5" />실제 인증 완료</span>}
                {(authErr || account?.last_test_ok === false) && (
                  <span className="w-full text-danger">{authErr || account?.last_error}</span>
                )}
              </div>
            </div>
          )}

          {/* AI 요청 한 줄 보완 */}
          <div className="flex gap-2">
            <input
              className="input flex-1 rounded-xl text-xs"
              value={instruction}
              onChange={(e) => setInstruction(e.target.value)}
              placeholder="추가 요청 (예: 조금 더 정중하게, 다음 주 화요일 회신 요청 강조)"
            />
            <button type="button" className="btn-ghost shrink-0 rounded-xl text-xs" disabled={busy} onClick={regenerate}>
              <OpticalPrism size={14} state={busy ? "thinking" : "idle"} className="text-accent" />초안 다시 쓰기
            </button>
          </div>

          <div className="space-y-2">
            <RecipientInput ref={toRef} label="받는 사람" value={toAddrs} onChange={setToAddrs} otherLabel="참조" otherValue={ccAddrs}
              startQuery={init?.to_query} placeholder="이름이나 메일 주소" people={people} onPeople={learnPeople}
              onSync={account?.verified ? syncContactsNow : undefined} syncing={syncingContacts} synced={syncCount} />
            <RecipientInput ref={ccRef} label="참조 (선택)" value={ccAddrs} onChange={setCcAddrs} otherLabel="받는 사람" otherValue={toAddrs}
              placeholder="이름이나 메일 주소" people={people} onPeople={learnPeople}
              onSync={account?.verified ? syncContactsNow : undefined} syncing={syncingContacts} synced={syncCount} />
          </div>

          <label className="block">
            <span className="label">제목</span>
            <input className="input rounded-xl font-medium" value={subject} onChange={(e) => setSubject(e.target.value)} placeholder="메일 제목" />
          </label>

          <label className="block">
            <span className="label">본문 (확인·수정 후 임시보관함 저장 또는 발송)</span>
            <textarea
              className="input min-h-[190px] rounded-xl bg-canvas p-3 text-sm leading-relaxed"
              value={bodyText}
              onChange={(e) => setBodyText(e.target.value)}
            />
          </label>

          {(attached.length > 0 || addable.length > 0) && (
            <div className="space-y-1.5 rounded-xl border border-line bg-overlay/[0.02] p-2.5 text-xs text-fg-secondary">
              <div className="flex flex-wrap items-center gap-1.5">
                <Paperclip className="h-3.5 w-3.5 text-accent" />
                <span className="font-medium">첨부</span>
                {summary && (
                  <span className="text-fg-muted">
                    수집 {summary.collected} · 선택 {summary.selected} · 전송 가능 {summary.sendable}
                  </span>
                )}
                {addable.length > 0 && (
                  <button type="button" className="btn-ghost ml-auto py-0.5 text-meta" onClick={() => setShowCollected((v) => !v)}>
                    {showCollected ? "취합 자료 닫기" : `취합 자료 ${addable.length}건 더 보기`}
                  </button>
                )}
              </div>
              {attached.map((a) => (
                <div key={a.path} className="flex items-center gap-2">
                  <span className={`truncate rounded-md border px-2 py-0.5 text-meta ${a.sendable ? "border-line bg-overlay/[0.04]" : "border-danger-icon/60 bg-danger-tint/40 text-danger"}`}>{a.name}</span>
                  {!a.sendable && <span className="text-danger">{a.reason_label} · 발송 불가</span>}
                  <button type="button" className="btn-ghost ml-auto py-0.5 text-meta" disabled={busy}
                    onClick={() => setAttachments(attached.filter((x) => x.path !== a.path))}>제외</button>
                </div>
              ))}
              {showCollected && addable.map((c) => (
                <div key={c.path} className="flex items-center gap-2 text-fg-muted">
                  <span className="truncate px-2 py-0.5 text-meta">{c.name}</span>
                  <button type="button" className="btn-ghost ml-auto py-0.5 text-meta" disabled={busy}
                    onClick={() => setAttachments([...attached, c])}>추가</button>
                </div>
              ))}
              {blocked.length > 0 && (
                <div className="text-danger">보낼 수 없는 첨부 {blocked.length}건을 제외하거나 교체해야 발송할 수 있습니다. 본문의 첨부 건수는 자동으로 맞춥니다.</div>
              )}
            </div>
          )}
        </div>

        {/* 하단 안전한 2단계 액션 바 */}
        <div className="flex flex-wrap items-center justify-end gap-2 border-t border-line px-4 py-3 pb-[calc(0.75rem+var(--safe-bottom))]">
          <button type="button" className="btn-ghost rounded-xl" onClick={onClose}>닫기</button>
          <button type="button" className="btn-ghost rounded-xl border-accent-line/40 text-accent" disabled={busy || !account?.verified} onClick={saveToImap}>
            <IconDownload className="h-4 w-4" />이카운트 임시보관함 저장
          </button>
          <button type="button" className="btn-primary rounded-xl font-bold" disabled={busy || !account?.configured || blocked.length > 0} onClick={sendNow}>
            <Send className="h-4 w-4" />확인 후 발송
          </button>
        </div>
      </div>
    </div>
  );
}
