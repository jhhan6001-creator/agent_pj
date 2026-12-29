// Platform 4.30.0 · 계정 확인 화면 (ADR 050). 아직 들어올 수 없는 사람이 보는 한 장이다.
//  - 가입은 「로그인 → 가입 요청 → 관리자 승인」 세 걸음이다. 지금 어느 걸음인지와 누를 단추 하나만 보인다(연결 안내와 같은 Steps)
//  - 거절 · 정지는 사람이 풀어야 하는 멈춤이라 붉은 ■ 로 알린다. 승인을 기다리는 것은 본인이 할 일이 없으므로 색을 쓰지 않는다
//  - 승인 여부는 10초마다 저절로 다시 묻는다(AuthContext). 「지금 확인」은 그사이에 바로 볼 때 누른다
//  - 4.30.1: 다른 메일로 들어와 멈춘 사람이 원래 계정으로 돌아갈 길. 모든 상태에서 「다른 계정으로 로그인」을 둔다
import { useEffect, useState, type ReactNode } from "react";
import { api, type AuthMe } from "../api/client";
import { ACCESS_LOGOUT, canSwitchAccount } from "../lib/accessLogout";
import { AUTH_SHOWCASE_PRESETS } from "../lib/beautyMedAssets";
import { AUTH_PHONE_URL } from "../lib/beautyMedAssets";
import { AUTH_ARTWORK_URL } from "../lib/tactileAssets";
import ActionButton from "./ActionButton";
import { AxMark } from "./fx/AxMark";
import { IconRefresh } from "./icons/AxIcons";
import { Step, Steps } from "./Steps";
import { Soft, Word } from "./ui";

/** 상태 → 제목과 지금 걸음(1 로그인 · 2 가입 요청 · 3 관리자 승인 · 0 걸음 없음) */
const GATE: Record<string, { title: string; at: 0 | 1 | 2 | 3 }> = {
  login: { title: "회사 계정으로 로그인하세요", at: 1 },
  unregistered: { title: "가입 승인이 필요합니다", at: 2 },
  pending: { title: "관리자 승인을 기다리고 있습니다", at: 3 },
  rejected: { title: "가입 요청이 거절되었습니다", at: 3 },
  suspended: { title: "정지된 계정입니다", at: 0 },
};

/** 바탕과 오른쪽 그림. 기다리는 화면과 확인 화면이 같은 자리를 쓴다 */
const Frame = ({ children }: { children: ReactNode }) => (
  <main className="auth-bg grid min-h-app place-items-center p-6 text-fg md:grid-cols-[60%_40%] md:py-0 md:pr-0">
    {children}
    <div className="auth-art h-full w-full" aria-hidden="true">
      <picture>
        <source media="(max-width: 767px)" srcSet={AUTH_PHONE_URL} />
        <img src={AUTH_ARTWORK_URL} alt="" decoding="async" draggable={false} width={1600} height={1200} />
      </picture>
      <span className="auth-caustic-beam" />
      <div className="gate-showcase glass-thin">
        <div className="flex items-center gap-3">
          <div className="gate-showcase-thumbs">
            {AUTH_SHOWCASE_PRESETS.map((p) => (
              <span key={p.id} className="gate-showcase-thumb">
                <img src={p.url} alt="" loading="lazy" decoding="async" draggable={false} width={48} height={48} />
              </span>
            ))}
          </div>
          <div className="min-w-0">
            <p className="text-t5 font-semibold text-fg-strong">뷰티 · 의료기기 선행연구 광학 실험대</p>
            <p className="truncate text-xs text-fg-muted">RF 고주파 · HIFU 초음파 · LED/VCSEL · 열제어 · 생체계측</p>
          </div>
        </div>
      </div>
    </div>
  </main>
);

/** 계정을 묻는 동안. 금방 끝나면 아무것도 깜빡이지 않도록 조금 늦게 나타난다 */
export const AccountWait = () => (
  <main className="auth-bg grid min-h-app place-items-center p-6">
    <p className="gate-wait" role="status"><AxMark size={28} />계정을 확인하는 중입니다.</p>
  </main>
);

export default function AccountGate({ me, reload }: { me: AuthMe; /** 다시 묻기. 실패하면 false */ reload: () => Promise<boolean> }) {
  const [busy, setBusy] = useState(false);
  const [fail, setFail] = useState<{ word: string; why: string; check?: boolean } | null>(null);
  useEffect(() => setFail((f) => (f?.check ? null : f)), [me]); // 저절로 다시 확인되면 앞선 「확인하지 못했습니다」는 지난 일이다
  const { title, at } = GATE[me.account_status] ?? GATE.suspended;
  const rejected = me.account_status === "rejected";
  const step = (n: number) => (n < at ? "done" as const : n === at ? "now" as const : "wait" as const);

  const signup = async () => {
    setBusy(true); setFail(null);
    try { await api.signup(); await reload(); }
    catch (e: any) { setFail({ word: "요청하지 못했습니다", why: e.message || "잠시 뒤 다시 눌러 주세요." }); }
    finally { setBusy(false); }
  };
  const check = async () => {
    const ok = await reload();
    setFail(ok ? null : { word: "확인하지 못했습니다", why: "네트워크 연결을 살핀 뒤 다시 눌러 주세요.", check: true });
    return ok;
  };

  return (
    <Frame>
      <section className="auth-card light-studio gate-card" aria-labelledby="gate-title">
        <img src="/brand/easytem-logo-horizontal-color.svg" alt="EASYTEM" className="gate-logo" draggable={false} />
        <p className="gate-brand"><span className="brand-nameplate-emblem" aria-hidden><AxMark size={20} plate /></span>선행연구팀 AX</p>
        <h1 id="gate-title">{title}<span className="light-beam-rule" data-tone={rejected || at === 0 ? "danger" : undefined} aria-hidden="true" /></h1>
        {at === 0 ? (
          <div className="gate-stop">
            <p><Word tone="danger" shape="stop">정지</Word>{me.email && <span><Soft>{me.email}</Soft></span>}</p>
            <p>관리자에게 문의하세요. 남긴 기록과 산출물은 그대로 보관됩니다.</p>
          </div>
        ) : (
          <Steps label="가입 차례">
            <Step n={1} title="회사 계정으로 로그인" state={step(1)}>
              {at === 1 ? <p>회사 주소로 다시 들어와 회사 이메일로 로그인하세요.</p> : me.email && <p><Soft>{me.email}</Soft></p>}
            </Step>
            <Step n={2} title="가입 요청" state={step(2)}>
              {at === 2 && <><p>요청하면 관리자의 승인 대기 목록에 올라갑니다.</p>
                <button type="button" className="btn-primary" disabled={busy} onClick={() => void signup()}>{busy ? "요청하는 중…" : "가입 요청하기"}</button></>}
            </Step>
            <Step n={3} title="관리자 승인" state={step(3)}>
              {rejected ? <p><Word tone="danger" shape="stop">거절됨</Word> 관리자에게 문의하세요.</p>
                : <p>승인되면 이 화면이 저절로 열립니다.</p>}
            </Step>
          </Steps>
        )}
        {fail && <p role="alert" className="gate-fail"><Word tone="danger" shape="stop">{fail.word}</Word><span>{fail.why}</span></p>}
        <div className="gate-foot">
          <ActionButton className="btn-quiet" icon={<IconRefresh className="h-4 w-4" />} done="확인됨" onAction={check}>지금 확인</ActionButton>
          <span>10초마다 저절로 확인합니다</span>
          {canSwitchAccount(me) && <a className="btn-ghost gate-switch" href={ACCESS_LOGOUT}>다른 계정으로 로그인</a>}
        </div>
      </section>
    </Frame>
  );
}
