import useSettingsChange from "../hooks/useSettingsChange";
// Platform 3.4.0 · 개인 설정 내 회사 메일(이카운트) 사전 동기화 · 서명 자동 불러오기 · 주소록 통합 관리
//   4.30.0: 연결 화면들과 같은 단계 모양(Steps). 지금 할 단계 하나만 채운 단추를 갖는다
import { useRef, useState } from "react";
import { Plus, Save, Trash2 } from "lucide-react";
import { IconRefresh, IconUpload } from "./icons/AxIcons";
import ActionButton from "./ActionButton";
import { api } from "../api/client";
import useLoad from "../hooks/useLoad";
import LoadState, { LoadFail, NotFresh, STALE } from "./LoadState";
import { Step, Steps } from "./Steps";
import { Card, Soft, Word } from "./ui";

const SHOWN = 40;

export default function MailPersonalSettings({ toast }: { toast: (t: string, tone?: "info" | "ok" | "err") => void }) {
  const [mailEmail, setMailEmail] = useState("");
  const [password, setPassword] = useState("");
  const [mailStatus, setMailStatus] = useState("");
  const [signature, setSignature] = useState("");
  const [newName, setNewName] = useState("");
  const [newAddr, setNewAddr] = useState("");
  const [busy, setBusy] = useState("");
  const fileRef = useRef<HTMLInputElement>(null);

  // 칸은 서버에서 읽었을 때만 채운다. 저장하고 받은 답을 넣을 때는(setAccount) 쓰던 서명을 건드리지 않는다
  const { data: account, lost, load, put: setAccount } = useLoad(async () => {
    const a = await api.mailAccount();
    setMailEmail(a.mail_email || "");
    setSignature(a.signature_text || "");
    return a;
  });
  const { data: book, lost: noBook, load: readBook, put: setContacts } = useLoad(() => api.mailContacts().then((r) => r.items));
  const contacts = book ?? [];
  useSettingsChange("mail", () => {
    void readBook();
    if (account && mailEmail === (account.mail_email || "") && signature === (account.signature_text || "")) void load();
  });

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

  /** 저장해 둔 비밀번호로 다시 로그인해 본다 */
  const recheck = async () => {
    setBusy("test");
    try { await api.testMailAccount(); setAccount(await api.mailAccount()); }
    catch (e: any) { toast(e.message, "err"); } finally { setBusy(""); }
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
      setContacts(contacts.filter((c) => c.contact_email !== em));
    } catch (e: any) { toast(e.message, "err"); }
  };

  // 지금 할 단계 하나만 진하다: 계정 → 서명 → 주소록. 앞 단계가 끝나야 뒤 단계의 자동 불러오기를 쓸 수 있다
  const verified = !!account?.verified, signed = !!signature.trim();
  const due = !verified ? 1 : !signed ? 2 : book && !book.length ? 3 : 0;
  const at = (n: number, done: boolean) => (done ? "done" : due === n ? "now" : "wait") as "done" | "now" | "wait";
  const changed = signature !== (account?.signature_text || "");
  const spin = (on: boolean) => `h-4 w-4 ${on ? "animate-spin motion-reduce:animate-none" : ""}`;

  return (
    <Card
      title="회사 메일"
      right={account && <><NotFresh lost={lost} />{verified ? <Word tone="accent" shape="ok">연결됨</Word> : <Word shape="idle">연결 전</Word>}</>}
    >
      {!account ? <LoadState what="회사 메일 상태를" lost={lost} retry={load} rows={3} cols={[2, 14, 10]} /> : <div className="px-5 py-5 max-md:px-4">
        <Steps label="회사 메일 준비">
          <Step n={1} title="계정 연결" note={verified ? account?.mail_email : undefined} state={at(1, verified)}>
            <p className="part-note">비밀번호는 암호화해 보관합니다. 저장할 때 이카운트에 실제로 로그인해 확인합니다.</p>
            <form className="flex flex-wrap gap-2" onSubmit={(e) => { e.preventDefault(); saveAccount(); }}>
              <input className="input min-w-0 flex-1 basis-56" type="email" autoComplete="username" value={mailEmail} onChange={(e) => setMailEmail(e.target.value)} aria-label="회사 메일 주소" placeholder="name@company.example" />
              <input className="input min-w-0 flex-1 basis-56" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} aria-label="이카운트 메일 비밀번호" placeholder="이카운트 메일 비밀번호" />
              <button type="submit" className={`${verified ? "btn-ghost" : "btn-primary"} touch max-md:w-full`} disabled={busy === "auth"}>
                {busy === "auth" ? "로그인 확인 중…" : "연결 검증 후 저장"}</button>
            </form>
            {account?.configured && !verified && account.last_error && (
              <div className="flex flex-wrap items-center gap-x-2.5">
                <Word tone="warn" shape="warn">연결 확인 실패</Word><span className="part-note min-w-0 break-words">{account.last_error}</span>
                <button type="button" className="btn-quiet" disabled={!!busy} onClick={() => void recheck()}>{busy === "test" ? "확인 중" : "다시 확인"}</button>
              </div>
            )}
            <details className="part-note">
              <summary>메일 서버 주소</summary>
              <p className="mt-1">받기 {account?.imap_host || "wmbox2.ecount.com"}:{account?.imap_port || 993} (IMAP · SSL)<br />
                보내기 {account?.smtp_host || "wsmtp.ecount.com"}:{account?.smtp_port || 465} (SMTP · SSL, 안 되면 587 TLS)</p>
            </details>
          </Step>

          <Step n={2} title="서명" state={at(2, signed)}>
            <p className="part-note">AI가 쓴 메일 초안 아래에 자동으로 붙습니다.</p>
            <textarea
              rows={4}
              className="input w-full leading-relaxed"
              value={signature}
              onChange={(e) => setSignature(e.target.value)}
              aria-label="메일 서명"
              placeholder={"예:\n홍길동 책임 | (주)예시회사 연구팀\nM. 010-0000-0000 | E. name@company.example"}
            />
            <div className="flex flex-wrap items-center gap-2">
              <button type="button" className="btn-ghost touch" disabled={!verified || busy === "sig_extract"} onClick={extractSignature}>
                <IconRefresh className={spin(busy === "sig_extract")} />{busy === "sig_extract" ? "보낸편지함 확인 중…" : "보낸편지함에서 불러오기"}</button>
              <ActionButton className={`${changed && verified ? "btn-primary" : "btn-ghost"} touch`} icon={<Save className="h-4 w-4" />} done="저장됨"
                disabled={!account?.configured || !changed} onAction={saveSignature}>서명 저장</ActionButton>
              {!verified && <span className="part-note">계정을 연결하면 쓸 수 있습니다.</span>}
            </div>
          </Step>

          <Step n={3} title="주소록" note={contacts.length ? `${contacts.length}명` : undefined} state={at(3, contacts.length > 0)}>
            <p className="part-note">메일을 주고받은 사람을 모읍니다. 이카운트 주소록에서 내보낸 CSV · vCard 파일도 올릴 수 있습니다.</p>
            <div className="flex flex-wrap items-center gap-2">
              <button type="button" className="btn-ghost touch" disabled={!verified || busy === "contacts"} onClick={syncContacts}>
                <IconRefresh className={spin(busy === "contacts")} />{busy === "contacts" ? "송수신함 확인 중…" : "송수신함에서 모으기"}</button>
              <button type="button" className="btn-ghost touch" disabled={busy === "import"} onClick={() => fileRef.current?.click()}>
                <IconUpload className="h-4 w-4" />{busy === "import" ? "읽는 중…" : "CSV · vCard 올리기"}</button>
              <input ref={fileRef} type="file" accept=".csv,.vcf,.txt" className="sr-only" tabIndex={-1} aria-label="주소록 파일" onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) importFile(f);
                e.target.value = "";
              }} />
              {mailStatus && <span role="status" className="part-note">{mailStatus}</span>}
            </div>
            {noBook && <LoadFail className="!border-0 !px-0 !py-0" word={book ? STALE : "주소록을 불러오지 못했습니다"} retry={readBook}>{noBook}</LoadFail>}
            {contacts.length > 0 && (
              <ul className="people-list" aria-label={`주소록 ${contacts.length}명`} tabIndex={contacts.length > 8 ? 0 : undefined}>
                {contacts.slice(0, SHOWN).map((c) => (
                  <li key={c.contact_email}>
                    <span className="min-w-0 flex-1">{c.display_name && <b>{c.display_name}</b>}<span><Soft>{c.contact_email}</Soft></span></span>
                    <button type="button" onClick={() => removeContact(c.contact_email)} aria-label={`${c.display_name || c.contact_email} 삭제`} title="주소록에서 삭제">
                      <Trash2 className="h-4 w-4" /></button>
                  </li>
                ))}
                {contacts.length > SHOWN && <li className="text-fg-muted">외 {contacts.length - SHOWN}명은 메일 초안의 받는 사람 칸에서 찾을 수 있습니다.</li>}
              </ul>
            )}
            <form className="flex flex-wrap gap-2" onSubmit={(e) => { e.preventDefault(); addOneContact(); }}>
              <input className="input min-w-0 flex-1 basis-32" value={newName} onChange={(e) => setNewName(e.target.value)} aria-label="이름" placeholder="이름" />
              <input className="input min-w-0 flex-[2] basis-56" value={newAddr} onChange={(e) => setNewAddr(e.target.value)} aria-label="메일 주소" placeholder="메일 주소 직접 추가" />
              <button type="submit" className="btn-ghost touch" disabled={!newAddr.includes("@")}><Plus className="h-4 w-4" />추가</button>
            </form>
          </Step>
        </Steps>
      </div>}
    </Card>
  );
}
