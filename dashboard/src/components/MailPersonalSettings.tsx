// Platform 3.4.0 · 개인 설정 내 회사 메일(이카운트) 사전 동기화 · 서명 자동 불러오기 · 주소록 통합 관리
import { useCallback, useEffect, useRef, useState } from "react";
import { Check, Plus, Save, Trash2 } from "lucide-react";
import { IconApprove, IconEdit, IconLock, IconMail, IconRefresh, IconTeam, IconUpload } from "./icons/AxIcons";
import ActionButton from "./ActionButton";
import { api, type MailAccount, type MailContact } from "../api/client";
import { Card } from "./ui";

export default function MailPersonalSettings({ toast }: { toast: (t: string, tone?: "info" | "ok" | "err") => void }) {
  const [account, setAccount] = useState<MailAccount | null>(null);
  const [mailEmail, setMailEmail] = useState("");
  const [password, setPassword] = useState("");
  const [mailStatus, setMailStatus] = useState("");
  const [signature, setSignature] = useState("");
  const [contacts, setContacts] = useState<MailContact[]>([]);
  const [newName, setNewName] = useState("");
  const [newAddr, setNewAddr] = useState("");
  const [busy, setBusy] = useState("");
  const fileRef = useRef<HTMLInputElement>(null);

  const load = useCallback(() => {
    api.mailAccount().then((a) => {
      setAccount(a);
      setMailEmail(a.mail_email || "");
      setSignature(a.signature_text || "");
    }).catch(() => undefined);
    api.mailContacts().then((r) => setContacts(r.items || [])).catch(() => undefined);
  }, []);

  useEffect(() => { load(); }, [load]);

  const saveAccount = async () => {
    if (!mailEmail.includes("@")) { toast("올바른 회사 메일 주소를 입력해 주세요.", "err"); return; }
    setBusy("auth");
    try {
      const a = await api.saveMailAccount({ mail_email: mailEmail, password, verify: true });
      setAccount(a);
      setPassword("");
      toast("이카운트 메일 실제 인증 및 암호화 저장을 완료했습니다.", "ok");
      // 인증 직후 주소록과 서명도 백그라운드 자동 불러오기 시도
      await syncContacts();
      if (!a.signature_text && !signature) await extractSignature();
    } catch (e: any) {
      toast(e.message, "err");
    } finally { setBusy(""); }
  };

  const syncContacts = async () => {
    setBusy("contacts");
    try {
      const r = await api.syncMailContacts();
      setMailStatus(`송수신함 ${r.scanned_messages}통 확인 · 주소록 전체 ${r.total_contacts}명 ${r.error || ""}`);
      setContacts(r.items || []);
      toast(r.ok ? `보낸편지함·받은편지함 ${r.scanned_messages}통 분석 → 주소록 ${r.total_contacts}명 동기화 완료` : `주소록 ${r.total_contacts}명 · ${r.error}`, r.ok ? "ok" : "info");
    } catch (e: any) { toast(e.message, "err"); } finally { setBusy(""); }
  };

  const extractSignature = async () => {
    setBusy("sig_extract");
    try {
      const r = await api.extractMailSignature();
      if (r.ok && r.signature_text) {
        setSignature(r.signature_text);
        toast(r.message, "ok");
      } else {
        toast(r.message || "서명을 찾지 못했습니다.", "info");
      }
    } catch (e: any) { toast(e.message, "err"); } finally { setBusy(""); }
  };

  const saveSignature = async (): Promise<boolean> => {
    try {
      setAccount(await api.saveMailSignature(signature));
      return true;
    } catch (e: any) { toast(e.message, "err"); return false; }
  };

  const importFile = async (file: File) => {
    setBusy("import");
    try {
      const r = await api.importMailContactsFile(file);
      setContacts(r.items || []);
      toast(`주소록 파일에서 ${r.imported}건을 가져왔습니다 (한글 인코딩 자동 감지).`, "ok");
    } catch (e: any) { toast(e.message, "err"); } finally { setBusy(""); }
  };

  const addOneContact = async () => {
    if (!newAddr.includes("@")) return;
    try {
      const r = await api.addMailContact(newAddr.trim(), newName.trim());
      setContacts(r.items || []);
      setNewName("");
      setNewAddr("");
      toast("연락처를 추가했습니다.", "ok");
    } catch (e: any) { toast(e.message, "err"); }
  };

  const removeContact = async (em: string) => {
    try {
      await api.deleteMailContact(em);
      setContacts((list) => list.filter((c) => c.contact_email !== em));
    } catch (e: any) { toast(e.message, "err"); }
  };

  return (
    <Card
      title="회사 메일"
      icon={<IconMail className="h-4 w-4 text-accent-icon" />}
      right={
        account?.verified ? (
          <span className="chip" data-tone="ok" title={account.mail_email}>
            <IconApprove className="h-3.5 w-3.5" />이카운트 인증됨
          </span>
        ) : (
          <span className="chip" data-tone="warn">사전 연동 필요</span>
        )
      }
    >
      <div className="space-y-5 px-5 py-4 text-sm">
        <p className="text-t5 text-fg-muted">
          계정 · 서명 · 주소록을 미리 맞춰 두면 AI 메일 초안을 바로 쓰고 임시저장 · 확인 발송할 수 있습니다.
        </p>

        {/* 1. 이카운트 계정 사전 인증 */}
        <div className="space-y-2.5 border-t border-line pt-5">
          {/* 4.15.0 10.9: 상자 없이 구분선으로 나눈 단계 행. 기술 설명은 제목에서 빼 내용 첫 줄로 */}
          <div className="flex items-center gap-2.5">
            <StepNum n={1} done={!!account?.verified} />
            <h3 className="text-t3 font-semibold text-fg-strong">계정 연결</h3>
            <span className="chip" data-tone={account?.verified ? "ok" : "neutral"}>{account?.verified ? "인증됨" : "미연결"}</span>
            <IconLock className="ml-auto h-4 w-4 text-fg-subtle" aria-hidden />
          </div>
          <p className="text-t5 text-fg-muted">암호화 보관 · 실제 IMAP/SMTP 로그인 검증</p>
          <div className="text-meta text-fg-muted">
            IMAP {account?.imap_host || "wmbox2.ecount.com"}:{account?.imap_port || 993} (SSL) · SMTP {account?.smtp_host || "wsmtp.ecount.com"}:{account?.smtp_port || 465} (SSL/587 TLS 자동 폴백)
          </div>
          <div className="grid gap-2 md:grid-cols-[1fr_1fr_auto]">
            <input className="input text-xs" value={mailEmail} onChange={(e) => setMailEmail(e.target.value)} placeholder="name@company.example" />
            <input className="input text-xs" type="password" value={password} onChange={(e) => setPassword(e.target.value)} placeholder="이카운트 메일 비밀번호" />
            <button type="button" className="btn-primary text-xs" disabled={busy === "auth"} onClick={saveAccount}>
              {busy === "auth" ? "실제 인증 중…" : "연결 검증 후 저장"}
            </button>
          </div>
          {account?.last_error && !account.verified && <div className="text-xs text-danger">{account.last_error}</div>}
        </div>

        {/* 2. 개인 메일 서명(Signature) */}
        <div className="space-y-2.5 border-t border-line pt-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2.5">
              <StepNum n={2} done={!!signature.trim()} />
              <h3 className="text-t3 font-semibold text-fg-strong">서명 불러오기</h3>
              <span className="chip" data-tone={signature.trim() ? "ok" : "neutral"}>{signature.trim() ? "입력됨" : "비어 있음"}</span>
              <IconEdit className="h-4 w-4 text-fg-subtle" aria-hidden />
            </div>
            <button type="button" className="btn-ghost py-1 text-xs" disabled={!account?.verified || busy === "sig_extract"} onClick={extractSignature}>
              <IconRefresh className={`h-3.5 w-3.5 ${busy === "sig_extract" ? "animate-spin motion-reduce:animate-none" : ""}`} />
              {busy === "sig_extract" ? "보낸편지함 분석 중…" : "보낸편지함에서 서명 자동 불러오기"}
            </button>
          </div>
          <p className="text-t5 text-fg-muted">AI 초안 아래에 자동으로 넣습니다.</p>
          <textarea
            rows={4}
            className="input w-full text-sm leading-relaxed"
            value={signature}
            onChange={(e) => setSignature(e.target.value)}
            placeholder={"예:\n홍길동 책임 | (주)예시회사 연구팀\nM. 010-0000-0000 | E. name@company.example"}
          />
          <div className="flex justify-end">
            <ActionButton className="btn-primary py-1 text-xs" icon={<Save className="h-3.5 w-3.5" />} done="서명을 저장했습니다"
              disabled={!account?.configured} onAction={saveSignature}>서명 저장</ActionButton>
          </div>
        </div>

        {/* 3. 이카운트 주소록 동기화 & 관리 */}
        <div className="space-y-2.5 border-t border-line pt-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2.5">
              <StepNum n={3} done={contacts.length > 0} />
              <h3 className="text-t3 font-semibold text-fg-strong">주소록</h3>
              <span className="chip num" data-tone={contacts.length ? "ok" : "neutral"}>{contacts.length}명</span>
              <IconTeam className="h-4 w-4 text-fg-subtle" aria-hidden />
            </div>
            <div className="flex flex-wrap gap-1.5">
              <button type="button" className="btn-ghost py-1 text-xs" disabled={!account?.verified || busy === "contacts"} onClick={syncContacts}>
                <IconRefresh className={`h-3.5 w-3.5 ${busy === "contacts" ? "animate-spin motion-reduce:animate-none" : ""}`} />
                {busy === "contacts" ? "송수신함 스캔 중…" : "이카운트 송수신함 주소록 동기화"}
              </button>
              <button type="button" className="btn-ghost py-1 text-xs" disabled={busy === "import"} onClick={() => fileRef.current?.click()}>
                <IconUpload className="h-3.5 w-3.5" />이카운트 CSV / vCard(.vcf) 가져오기
              </button>
              <input ref={fileRef} type="file" accept=".csv,.vcf,.txt" className="sr-only" onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) importFile(f);
                e.target.value = "";
              }} />
            </div>
          </div>
          <p className="text-meta text-fg-muted">
            {mailStatus && <span role="status" className="mb-2 block text-fg">{mailStatus}</span>}
            이카운트 웹메일 보낸편지함·받은편지함 최근 송수신자에서 자동으로 주소록을 모으며, 이카운트 웹메일 [주소록 → 내보내기(CSV/vCard)] 파일(한글 CP949/UTF-8 자동 인식)도 바로 올릴 수 있습니다.
          </p>
          <div className="flex flex-wrap gap-2">
            <input className="input h-8 w-36 text-xs" value={newName} onChange={(e) => setNewName(e.target.value)} placeholder="이름 (예: 김부장)" />
            <input className="input h-8 flex-1 min-w-[180px] text-xs" value={newAddr} onChange={(e) => setNewAddr(e.target.value)} placeholder="이메일 주소 직접 추가" />
            <button type="button" className="btn-ghost h-8 text-xs" disabled={!newAddr.includes("@")} onClick={addOneContact}>
              <Plus className="h-3.5 w-3.5" />추가
            </button>
          </div>
          {contacts.length > 0 && (
            <div className="flex max-h-36 flex-wrap gap-1.5 overflow-y-auto pt-1">
              {contacts.slice(0, 40).map((c) => (
                <span key={c.contact_email} className="inline-flex items-center gap-1 rounded-full border border-line bg-overlay/[0.04] px-2.5 py-0.5 text-meta text-fg">
                  <span>{c.display_name ? `${c.display_name} <${c.contact_email}>` : c.contact_email}</span>
                  <button type="button" onClick={() => removeContact(c.contact_email)} className="text-fg-subtle hover:text-danger" aria-label="삭제">
                    <Trash2 className="h-3 w-3" />
                  </button>
                </span>
              ))}
            </div>
          )}
        </div>
      </div>
    </Card>
  );
}

// 4.15.0 10.9 단계 번호 원 24px(10.8 규칙): 대기 surface-sunken, 완료 accent-solid + 흰 체크
function StepNum({ n, done }: { n: number; done: boolean }) {
  return (
    <span className={`num inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-xs font-semibold ${done ? "bg-accent-solid text-fg-on-accent" : "bg-surface-sunken text-fg-secondary"}`}>
      {done ? <Check className="h-3.5 w-3.5" strokeWidth={2.5} aria-label={`${n}단계 완료`} /> : n}
    </span>
  );
}
