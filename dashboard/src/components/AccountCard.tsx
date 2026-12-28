// 4.29.0 내 계정과 함께 일하는 사람 (ADR 049): 지금 어느 계정으로 들어와 있고 누가 무엇을 하는지 어느 화면에서나 보이게 한다.
//  · PC 는 사이드바 로고 바로 아래, 휴대폰은 머리줄 오른쪽 동그라미. 같은 내용을 창 · 시트로 나눠 보여 준다
//  · 여기 보이는 이름이 변경 이력에 남는 이름이다. 팀원 목록에 없는 계정으로 들어왔으면 바로 알린다
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { ChevronRight, ChevronsUpDown, Eye, LogOut } from "lucide-react";
import { ACCESS_LOGOUT } from "../lib/accessLogout";
import { api, type TeamNowPerson } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { useAccount, type Account } from "../hooks/useAccount";
import type { Route } from "../layouts/AppShell";
import { whatText } from "../lib/changes";
import { roleName } from "../lib/people";
import { useTeamNow } from "../lib/teamNow";
import { useSessionState } from "../lib/viewState";
import { clockOf, whenText } from "../lib/when";
import { AnchoredPopover } from "./AnchoredPopover";
import { IconHistory, IconImage, IconSettings } from "./icons/AxIcons";
import MobileBottomSheet from "./MobileBottomSheet";
import { AvatarStack, PersonAvatar, RoleBadge } from "./People";
import { CloseButton, Soft } from "./ui";

type Go = (r: Route) => void;
const LOGOUT = ACCESS_LOGOUT; // Cloudflare Access: 이 대시보드의 로그인만 끝내고 로그인 화면으로 보낸다
const relogin = () => window.location.reload(); // 로그인이 끊겼으면 새로 고칠 때 로그인 화면으로 간다

/** 내 역할. 팀원 목록에 없는 계정이면 역할 대신 그 사실을 알린다 */
function MyBadge({ account }: { account: Account }) {
  return account.member ? <RoleBadge role={account.role} /> : <span className="shrink-0 rounded-md bg-warn-tint px-1.5 text-aux font-semibold text-warn">미등록</span>;
}

/** 이름 · 역할 · 이메일. end: 이름 줄 오른쪽 끝 (이메일이 칸 끝까지 보이게 아래 줄은 비워 둔다). 이메일은 자르지 않고 @ 앞에서 꺾는다.
 *  로그인을 확인하지 못했으면 그 사실을 적는다 */
function Identity({ size, end }: { size: number; end?: ReactNode }) {
  const account = useAccount();
  if (!account) return (
    <>
      <PersonAvatar name="?" size={size} />
      <span className="min-w-0 flex-1">
        <span className="block truncate text-t3 font-semibold text-fg-strong">로그인 확인 안 됨</span>
        <span className="block truncate text-aux text-warn">눌러서 다시 로그인</span>
      </span>
    </>
  );
  return (
    <>
      <PersonAvatar name={account.name} size={size} me />
      <span className="min-w-0 flex-1">
        <span className="flex items-center gap-1.5">
          <span className="truncate text-t3 font-semibold text-fg-strong">{account.name}</span>
          <MyBadge account={account} />
          {end}
        </span>
        <span className={`block text-aux ${account.member ? "text-fg-muted" : "text-warn"}`}>
          {account.email ? <Soft>{account.email}</Soft> : "로그인 없이 연 화면"}</span>
      </span>
    </>
  );
}

function MenuRow({ icon, children, ...to }: { icon: ReactNode; children: ReactNode; onClick?: () => void; href?: string }) {
  const Tag = to.href ? "a" : "button";
  return (
    <Tag {...to} {...(to.href ? {} : { type: "button" as const })}
      className="flex min-h-[2.6rem] w-full items-center gap-2.5 px-3.5 text-left text-t4 text-fg hover:bg-surface-hover max-md:min-h-[3.25rem] max-md:px-4">
      <span className="text-fg-muted" aria-hidden="true">{icon}</span>{children}
    </Tag>
  );
}

function AccountMenu({ go }: { go: Go }) {
  const { me, can, setPreview } = useAuth();
  const account = useAccount();
  const icon = "h-[18px] w-[18px]";
  return (
    <div className="py-1.5">
      {can("view_team_pulse") && <MenuRow icon={<IconHistory className={icon} />} onClick={() => go({ page: "history", by: "me" })}>내 작업 이력</MenuRow>}
      <MenuRow icon={<IconSettings className={icon} />} onClick={() => go({ page: "settings" })}>내 설정 · 프로필 사진</MenuRow>
      {me?.local && <MenuRow icon={<Eye className={icon} />} onClick={() => setPreview(me.preview ? null : "member")}>
        {me.preview ? "팀원 화면 미리보기 끝내기" : "팀원 화면 미리보기"}</MenuRow>}
      {account?.canLogout && <MenuRow icon={<LogOut className={icon} />} href={LOGOUT}>다른 계정으로 로그인</MenuRow>}
    </div>
  );
}

/** 지금 하는 일. 없으면 마지막으로 바꾼 것 */
function doing(p: TeamNowPerson): string {
  const now = [
    p.task && `AI 작업 중 · ${p.task.project_name} · ${clockOf(p.task.since)}부터`,
    p.online && p.project_name && p.project_id !== p.task?.project_id && `${p.project_name} 보는 중`,
  ].filter(Boolean);
  if (now.length) return now.join(" · ");
  return p.last_change ? `${whenText(p.last_change.at)} · ${whatText(p.last_change)}` : p.online ? "대시보드를 켜 둠" : "남은 기록 없음";
}

export function TeamNowList({ go }: { go: Go }) {
  const { people } = useTeamNow();
  const groups = [["접속 중", people.filter((p) => p.online)], ["자리에 없음", people.filter((p) => !p.online)]] as const;
  return (
    <>
      {groups.filter(([, list]) => list.length).map(([title, list]) => (
        <section key={title} aria-label={title} className="border-b border-line py-2 last:border-b-0">
          <h3 className="px-3.5 pb-1 pt-0.5 text-aux font-semibold text-fg-muted max-md:px-4">{title} <span className="num">{list.length}</span>명</h3>
          {list.map((p) => (
            <button key={p.email} type="button" title={`${p.name} · ${p.email} 작업 이력 보기`} onClick={() => go({ page: "history", by: p.me ? "me" : p.email })}
              className="flex w-full items-start gap-2.5 px-3.5 py-2 text-left hover:bg-surface-hover max-md:px-4 max-md:py-2.5">
              <PersonAvatar name={p.name} size={32} me={p.me} online={p.online} />
              <span className="min-w-0 flex-1">
                <span className="flex items-center gap-1.5">
                  <span className="truncate text-t4 font-semibold text-fg-strong">{p.name}</span>
                  <span className={`shrink-0 text-aux ${p.registered ? "text-fg-muted" : "text-warn"}`}>
                    {p.me ? "나" : p.registered ? roleName(p.role) : "등록 안 된 계정"}</span>
                </span>
                <span className="line-clamp-2 break-keep text-aux text-fg-secondary">{doing(p)}</span>
              </span>
            </button>
          ))}
        </section>
      ))}
    </>
  );
}

/** PC 사이드바: 내 계정 + 접속 중인 사람 */
export function AccountCard({ go, connected }: { go: Go; connected: boolean }) {
  const account = useAccount();
  const { people, everyone } = useTeamNow();
  const [open, setOpen] = useState<"" | "account" | "team">("");
  const close = useCallback(() => setOpen(""), []);
  const mine = useRef<HTMLButtonElement>(null), team = useRef<HTMLButtonElement>(null);
  const jump: Go = (r) => { close(); go(r); };
  const online = people.filter((p) => p.online);
  return (
    <section aria-label="내 계정과 접속 중인 사람" className="side-account mx-3 mb-3 rounded-xl border border-line bg-surface">
      <button ref={mine} type="button" className="flex w-full items-center gap-2.5 rounded-t-xl py-1.5 pl-2.5 pr-2 text-left hover:bg-surface-hover"
        {...(account ? { "aria-haspopup": "dialog", "aria-expanded": open === "account", onClick: () => setOpen(open === "account" ? "" : "account") } : { onClick: relogin })}>
        <Identity size={38} end={<ChevronsUpDown className="ml-auto h-3.5 w-3.5 shrink-0 text-fg-subtle" aria-hidden="true" />} />
      </button>
      <button ref={team} type="button" aria-haspopup="dialog" aria-expanded={open === "team"} disabled={!everyone || !people.length}
        onClick={() => setOpen(open === "team" ? "" : "team")} title={connected ? undefined : "끊긴 연결을 자동으로 다시 잇고 있습니다"}
        className="flex min-h-[2.1rem] w-full items-center gap-2 rounded-b-xl border-t border-line py-1 pl-3 pr-2.5 text-left text-aux text-fg-secondary enabled:hover:bg-surface-hover">
        <span className="led" data-tone={connected ? "ok" : "warn"} aria-hidden="true" />
        <span className="flex-1">{!connected ? "재연결 중" : everyone && online.length ? <>접속 중 <b className="num font-semibold text-fg-strong">{online.length}</b>명</> : "실시간 연결됨"}</span>
        <AvatarStack people={online.filter((p) => !p.me)} />
      </button>
      <AnchoredPopover anchor={mine} open={open === "account"} onClose={close} label="내 계정" width={264}><AccountMenu go={jump} /></AnchoredPopover>
      <AnchoredPopover anchor={team} open={open === "team"} onClose={close} label="접속 중인 사람" width={340}><TeamNowList go={jump} /></AnchoredPopover>
    </section>
  );
}

/** 휴대폰: 누르면 내 계정과 접속 중인 사람 시트가 열린다. children 이 없으면 머리줄의 동그라미다 */
export function AccountButton({ go, children, className = "touch-icon relative shrink-0 rounded-full" }: { go: Go; children?: ReactNode; className?: string }) {
  const account = useAccount();
  const { everyone } = useTeamNow();
  const [open, setOpen] = useState(false);
  const close = useCallback(() => setOpen(false), []);
  const jump: Go = (r) => { close(); go(r); };
  const label = account ? `내 계정 · ${account.name} ${roleName(account.role)}` : "로그인 확인 안 됨 · 다시 로그인";
  return (
    <>
      <button type="button" className={className} aria-label={children ? undefined : label}
        {...(account ? { "aria-haspopup": "dialog", onClick: () => setOpen(true) } : { onClick: relogin })}>
        {children ?? <>
          <PersonAvatar name={account?.name ?? "?"} size={32} me={!!account} />
          {!account?.member && <span className="led absolute right-1 top-1" data-tone="warn" aria-hidden="true" />}
        </>}
      </button>
      <MobileBottomSheet open={open} onClose={close} title="내 계정">
        <div className="flex items-center gap-3 border-b border-line px-4 py-3.5"><Identity size={44} /></div>
        <div className="border-b border-line"><AccountMenu go={jump} /></div>
        {everyone && <TeamNowList go={jump} />}
      </MobileBottomSheet>
    </>
  );
}

/** 더보기 맨 위: 내 계정과 접속 중인 사람을 한 단추로 */
export function AccountHead({ go, connected }: { go: Go; connected: boolean }) {
  const { people, everyone } = useTeamNow();
  const online = people.filter((p) => p.online);
  return (
    <AccountButton go={go} className="flex w-full items-center gap-3 border-b border-line px-4 py-4 text-left active:bg-overlay/[0.05]">
      <Identity size={48} />
      <span className="flex shrink-0 flex-col items-end gap-1">
        <AvatarStack people={online.filter((p) => !p.me)} max={3} />
        <span className="flex items-center gap-1.5 text-aux text-fg-muted">
          <span className="led" data-tone={connected ? "ok" : "warn"} aria-hidden="true" />
          {!connected ? "재연결 중" : everyone && online.length ? `접속 중 ${online.length}명` : "연결됨"}</span>
      </span>
      <ChevronRight className="h-4 w-4 shrink-0 text-fg-subtle" aria-hidden="true" />
    </AccountButton>
  );
}

function AccountPhotoControls({ hasPhoto }: { hasPhoto: boolean }) {
  const { reload } = useAuth();
  const input = useRef<HTMLInputElement>(null);
  const [chosen, setChosen] = useState<{ file: File; url: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  useEffect(() => () => { if (chosen) URL.revokeObjectURL(chosen.url); }, [chosen]);

  const apply = async (file?: File) => {
    setBusy(true);
    setError("");
    setMessage("");
    try {
      if (file) await api.uploadAvatar(file);
      else await api.deleteAvatar();
      setChosen(null);
      const refreshed = await reload();
      setMessage(refreshed ? (file ? "프로필 사진을 바꿨습니다." : "기본 아이콘으로 돌아왔습니다.")
        : "변경을 저장했습니다. 화면을 새로 고쳐 확인하세요.");
    } catch (e) {
      setError((e as Error).message || "사진을 변경하지 못했습니다.");
    } finally { setBusy(false); }
  };

  return (
    <div className="w-full space-y-2">
      <input type="file" ref={input} className="hidden" accept="image/jpeg,image/png,image/webp" onChange={(e) => {
        const file = e.currentTarget.files?.[0];
        e.currentTarget.value = "";
        if (!file) return;
        setError("");
        setMessage("");
        setChosen(null);
        if (file.size > 8 * 1024 * 1024) { setError("사진을 8MB 이하로 줄여 주세요."); return; }
        setChosen({ file, url: URL.createObjectURL(file) });
      }} />
      <div className="flex flex-wrap items-center gap-2">
        {chosen ? <>
          <img src={chosen.url} alt="프로필 사진 미리보기" className="h-14 w-14 rounded-full border border-line object-cover"
            onError={() => { setChosen(null); setError("사진을 열 수 없습니다. JPG · PNG · WebP 파일을 선택하세요."); }} />
          <button type="button" className="btn-primary" disabled={busy} onClick={() => void apply(chosen.file)}>{busy ? "저장 중" : "사진 저장"}</button>
          <button type="button" className="btn-ghost" disabled={busy} onClick={() => setChosen(null)}>취소</button>
        </> : <>
          <button type="button" className="btn-ghost" disabled={busy} onClick={() => input.current?.click()}><IconImage className="h-4 w-4" aria-hidden />프로필 사진 바꾸기</button>
          {hasPhoto && <button type="button" className="btn-ghost" disabled={busy} onClick={() => void apply()}>기본 아이콘으로</button>}
        </>}
      </div>
      {error && <p role="alert" className="text-t4-sub text-danger">{error}</p>}
      {message && <p role="status" className="text-t4-sub text-fg-secondary">{message}</p>}
    </div>
  );
}

/** 내 설정의 「내 계정」: 로그인한 계정 · 역할 · 등록 여부 */
export function AccountPanel({ go }: { go: Go }) {
  const { can, me } = useAuth();
  const account = useAccount();
  if (!account) return null;
  const rows: [string, ReactNode, string][] = [
    ["로그인 계정", account.email ? <Soft>{account.email}</Soft> : "로그인 없이 연 화면", ""],
    ["역할", roleName(account.role), ""],
    ["팀원 등록", account.member ? "등록됨" : "팀원 목록에 없음", account.member ? "" : "text-warn"],
  ];
  return (
    <div className="flex flex-wrap items-center gap-x-8 gap-y-4">
      <div className="flex items-center gap-3.5">
        <PersonAvatar name={account.name} size={56} me />
        <span className="flex items-center gap-2 text-t2 text-fg-strong">{account.name}<MyBadge account={account} /></span>
      </div>
      <dl className="grid min-w-0 flex-1 basis-64 grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-1.5 text-t4">
        {rows.map(([label, value, tone]) => [
          <dt key={label} className="text-fg-muted">{label}</dt>, <dd key={label + "v"} className={tone || "text-fg-strong"}>{value}</dd>])}
      </dl>
      {me?.active && !me.preview && <AccountPhotoControls key={account.email} hasPhoto={!!account.avatarSha} />}
      <div className="flex w-full flex-wrap items-center gap-2 border-t border-line pt-4">
        <p className="min-w-0 flex-1 basis-64 break-keep text-t4-sub text-fg-muted">여기서 한 일은 이 이름으로 변경 이력에 남습니다. 이름과 역할은 팀장이 지식·기준 관리에서 바꿉니다.</p>
        {can("view_team_pulse") && <button type="button" className="btn-ghost" onClick={() => go({ page: "history", by: "me" })}><IconHistory className="h-4 w-4" aria-hidden />내 작업 이력</button>}
        {account.canLogout && <a className="btn-ghost" href={LOGOUT}><LogOut className="h-4 w-4" aria-hidden />다른 계정으로 로그인</a>}
      </div>
    </div>
  );
}

/** 팀원 목록에 없는 계정으로 들어왔을 때. 기록이 이메일 이름으로만 남고 내 PC 연결이 막힌다(core/connect_devices.py) */
export function AccountNotice() {
  const account = useAccount();
  const [hidden, setHidden] = useSessionState("rdax.accountNotice", "");
  if (!account || account.member || hidden === account.email + "!") return null;
  return (
    <div role="status" className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-warn-icon/40 bg-warn-tint px-7 py-2 text-t4 text-fg max-md:items-start max-md:px-4">
      <p className="min-w-0 flex-1 break-keep">
        {account.email
          ? <><b className="font-semibold"><Soft>{account.email}</Soft></b> 계정은 팀원 목록에 없습니다. 하는 일이 이메일 이름으로만 남고 내 PC 연결을 쓸 수 없습니다. 등록된 계정으로 다시 로그인하거나 팀장에게 등록을 요청하세요.</>
          : <>로그인 없이 연 화면입니다. 여기서 하는 일은 「{account.name}」 이름으로 남습니다. 내 이름으로 남기려면 회사 주소로 로그인해 여세요.</>}
      </p>
      <CloseButton label="안내 닫기" className="-mr-2 md:order-last" onClick={() => setHidden(account.email + "!")} />
      {account.canLogout && <span className="shrink-0 max-md:w-full max-md:pb-1"><a href={LOGOUT} className="btn-ghost">다른 계정으로 로그인</a></span>}
    </div>
  );
}
