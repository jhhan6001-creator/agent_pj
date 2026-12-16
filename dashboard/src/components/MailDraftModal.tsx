// Engine 2.8 / Platform 1.19 · 이카운트(ECOUNT) 회사 메일 AI 초안 · 임시보관함 저장 · 확인 후 발송 모달
import { useEffect, useRef, useState } from "react";
import { BookUser, CheckCircle2, FolderDown, Lock, Mail, Paperclip, RefreshCw, Send, Settings, Sparkles, Upload, X } from "lucide-react";
import { api, type MailAccount, type MailContact, type MailDraft } from "../api/client";

export interface MailDraftInit {
  context_type?: string;
  context_id?: string;
  instruction?: string;
  to_addrs?: string;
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
  const [syncingContacts, setSyncingContacts] = useState(false);
  const [authErr, setAuthErr] = useState("");
  const importRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!open) return;
    setAuthErr("");
    api.mailAccount().then((acc) => {
      setAccount(acc);
      setMailEmail(acc.mail_email || "");
      setShowSetup(!acc.verified);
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

  const appendRecipient = (addr: string) => {
    const cur = toAddrs.split(",").map((s) => s.trim()).filter(Boolean);
    if (!cur.includes(addr)) setToAddrs([...cur, addr].join(", "));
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
      });
      setDraft(d);
      setSubject(d.subject);
      setBodyText(d.body_text);
      toast("메일 초안을 새로 작성했습니다.", "ok");
    } catch (e: any) { toast(e.message, "err"); } finally { setBusy(false); }
  };

  const syncEdits = async (): Promise<MailDraft | null> => {
    if (!draft) return null;
    const updated = await api.updateMailDraft(draft.id, {
      to_addrs: toAddrs, cc_addrs: ccAddrs, subject, body_text: bodyText,
    });
    setDraft(updated);
    return updated;
  };

  const saveToImap = async () => {
    setBusy(true);
    try {
      const cur = await syncEdits();
      if (!cur) return;
      const res = await api.saveMailDraftImap(cur.id);
      setDraft(res);
      toast(`이카운트 '${res.imap_folder || "임시보관함"}'에 초안을 저장했습니다.`, "ok");
    } catch (e: any) { toast(e.message, "err"); } finally { setBusy(false); }
  };

  const sendNow = async () => {
    if (!toAddrs.trim()) { toast("받는 사람(To) 이메일을 입력해 주세요.", "err"); return; }
    if (!window.confirm(`받는 사람: ${toAddrs}\n제목: ${subject}\n\n이 내용으로 실제 회사 메일을 발송할까요?`)) return;
    setBusy(true);
    try {
      const cur = await syncEdits();
      if (!cur) return;
      const res = await api.sendMailDraft(cur.id, true);
      setDraft(res);
      toast("회사 메일을 발송했습니다 (보낸편지함 자동 보관).", "ok");
      onClose();
    } catch (e: any) { toast(e.message, "err"); } finally { setBusy(false); }
  };

  return (
    <div
      className="fixed inset-0 z-[80] flex items-end justify-center bg-black/70 p-0 backdrop-blur-sm md:items-center md:p-6"
      onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}
    >
      <div
        role="dialog"
        aria-label="회사 메일 초안 및 발송"
        className="flex max-h-[92dvh] w-full flex-col overflow-hidden rounded-t-2xl border border-white/[0.12] bg-[#0F1218] shadow-2xl md:max-w-2xl md:rounded-2xl"
      >
        {/* 헤더 */}
        <div className="flex items-center gap-2.5 border-b border-white/[0.08] px-4 py-3.5">
          <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-[#01B2BA]/20 text-[#5EEAD4]">
            <Mail className="h-4 w-4" />
          </span>
          <div className="min-w-0 flex-1">
            <h2 className="text-base font-bold text-zinc-50">회사 메일 AI 초안 · 발송</h2>
            <p className="text-xs text-zinc-400">
              이카운트({account?.smtp_host || "wsmtp.ecount.com"}) · 무승인 자동 발송 차단 · 임시보관함 저장 지원
            </p>
          </div>
          <button
            type="button"
            onClick={() => setShowSetup((v) => !v)}
            className={`btn-ghost rounded-lg px-2.5 py-1 text-xs ${account?.verified ? "text-emerald-300" : "text-amber-300"}`}
            title="메일 계정 설정"
          >
            <Settings className="h-3.5 w-3.5" />
            <span>{account?.verified ? "이카운트 인증됨" : "이카운트 연동 필요"}</span>
          </button>
          <button type="button" onClick={onClose} aria-label="닫기" className="touch-icon rounded-full text-zinc-400">
            <X className="h-5 w-5" />
          </button>
        </div>

        {/* 본문 */}
        <div className="min-h-0 flex-1 space-y-3 overflow-y-auto px-4 py-4">
          {/* 메일 계정 암호화 연결 패널 */}
          {showSetup && (
            <div className="space-y-2.5 rounded-xl border border-[#01B2BA]/35 bg-[#0A0E14] p-3.5 text-xs">
              <div className="flex items-center gap-1.5 font-semibold text-[#7CEAEF]">
                <Lock className="h-3.5 w-3.5" />
                <span>이카운트 회사 메일 연결 (비밀번호는 Fernet 암호화 보관)</span>
              </div>
              <div className="text-[11px] text-zinc-400">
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
                    <RefreshCw className={`h-3.5 w-3.5 ${syncingContacts ? "animate-spin" : ""}`} />
                    주소록 동기화 ({contacts.length})
                  </button>
                )}
                <button type="button" className="btn-ghost rounded-lg text-xs" onClick={() => importRef.current?.click()}>
                  <Upload className="h-3.5 w-3.5" />CSV/vCard 가져오기
                </button>
                <input ref={importRef} type="file" accept=".csv,.vcf,.txt" className="sr-only" onChange={(e) => {
                  const f = e.target.files?.[0];
                  if (f) handleImportFile(f);
                  e.target.value = "";
                }} />
                {account?.verified && <span className="inline-flex items-center gap-1 text-emerald-300"><CheckCircle2 className="h-3.5 w-3.5" />실제 인증 완료</span>}
                {(authErr || account?.last_test_ok === false) && (
                  <span className="w-full text-rose-300">{authErr || account?.last_error}</span>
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
              <Sparkles className="h-3.5 w-3.5 text-[#5EEAD4]" />초안 다시 쓰기
            </button>
          </div>

          <div className="grid gap-2 sm:grid-cols-2">
            <label className="block">
              <span className="label">받는 사람 (To)</span>
              <input className="input rounded-xl" value={toAddrs} onChange={(e) => setToAddrs(e.target.value)} placeholder="partner@vendor.co.kr" />
            </label>
            <label className="block">
              <span className="label">참조 (Cc, 선택)</span>
              <input className="input rounded-xl" value={ccAddrs} onChange={(e) => setCcAddrs(e.target.value)} placeholder="team@easytem.co.kr" />
            </label>
          </div>

          {contacts.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
              <span className="inline-flex items-center gap-1 text-zinc-400">
                <BookUser className="h-3.5 w-3.5 text-[#5EEAD4]" />주소록 빠른 선택:
              </span>
              {contacts.slice(0, 8).map((c) => (
                <button
                  key={c.contact_email}
                  type="button"
                  onClick={() => appendRecipient(c.contact_email)}
                  className="rounded-full border border-white/10 bg-white/[0.04] px-2 py-0.5 text-zinc-200 hover:border-[#01B2BA]/50 hover:bg-[#01B2BA]/15"
                  title={c.contact_email}
                >
                  {c.display_name ? `${c.display_name} (${c.contact_email.split("@")[0]})` : c.contact_email}
                </button>
              ))}
            </div>
          )}

          <label className="block">
            <span className="label">제목</span>
            <input className="input rounded-xl font-medium" value={subject} onChange={(e) => setSubject(e.target.value)} placeholder="메일 제목" />
          </label>

          <label className="block">
            <span className="label">본문 (확인·수정 후 임시보관함 저장 또는 발송)</span>
            <textarea
              className="input min-h-[190px] rounded-xl bg-[#090B10] p-3 text-sm leading-relaxed"
              value={bodyText}
              onChange={(e) => setBodyText(e.target.value)}
            />
          </label>

          {(draft?.attachments?.length ?? 0) > 0 && (
            <div className="flex flex-wrap items-center gap-1.5 text-xs text-zinc-300">
              <Paperclip className="h-3.5 w-3.5 text-[#5EEAD4]" />
              <span>자동 연결 첨부파일:</span>
              {draft!.attachments.map((a, idx) => (
                <span key={idx} className="rounded-md border border-white/10 bg-white/[0.04] px-2 py-0.5 text-[11px]">{a.name}</span>
              ))}
            </div>
          )}
        </div>

        {/* 하단 안전한 2단계 액션 바 */}
        <div className="flex flex-wrap items-center justify-end gap-2 border-t border-white/[0.08] px-4 py-3 pb-[calc(0.75rem+var(--safe-bottom))]">
          <button type="button" className="btn-ghost rounded-xl" onClick={onClose}>닫기</button>
          <button type="button" className="btn-ghost rounded-xl border-[#01B2BA]/40 text-[#7CEAEF]" disabled={busy || !account?.verified} onClick={saveToImap}>
            <FolderDown className="h-4 w-4" />이카운트 임시보관함 저장
          </button>
          <button type="button" className="btn-primary rounded-xl font-bold" disabled={busy || !account?.configured || !toAddrs.trim()} onClick={sendNow}>
            <Send className="h-4 w-4" />확인 후 발송
          </button>
        </div>
      </div>
    </div>
  );
}
