// Platform 1.9.0: 달력 · 연간 보기의 담당자 · 작성자 표시와 담당자 고르기
// Platform 4.29.0: 사람을 늘 같은 모양으로 — 동그란 얼굴 자리(이름 두 글자) + 이름. 나는 짙은 바탕, AI 는 둥근 네모
import { useEffect, useState } from "react";
import { accountAvatarUrl, api, type ChangeRow, type MadeBy, type Person } from "../api/client";
import { useAccount } from "../hooks/useAccount";
import { authorName } from "../lib/library";
import { initials, roleName } from "../lib/people";
import { useTeamNow } from "../lib/teamNow";
import { AxMark } from "./fx/AxMark";
import { IconSettings } from "./icons/AxIcons";
import FileImage from "./FileImage";

const rem = (px: number) => `${px / 15}rem`; // 글자 크기 「크게」 에서 함께 커진다

/** 사람 표시. 옆에 이름을 함께 쓴다. 두 글자는 그림으로만 그려서 화면 낭독기에도, 이름을 복사할 때도 끼어들지 않는다. online: 초록 점 */
export function PersonAvatar({ name, size = 32, me = false, online = false, className = "" }: {
  name: string; size?: number; me?: boolean; online?: boolean; className?: string;
}) {
  const account = useAccount();
  const photo = me && account?.avatarSha;
  return (
    <span aria-hidden="true" data-initials={initials(name, size >= 32 ? 2 : 1)} style={{ width: rem(size), height: rem(size) }}
      className={`relative inline-grid shrink-0 select-none place-items-center rounded-full border text-aux font-semibold leading-none before:content-[attr(data-initials)] ${
        me ? "border-fg bg-fg text-surface" : "border-line-strong bg-surface text-fg-secondary"} ${className}`}>
      {photo && <FileImage src={accountAvatarUrl(photo)} lost={null} alt="" className="absolute inset-0 h-full w-full rounded-full object-cover" />}
      {online && <span className="absolute -bottom-px -right-px h-2.5 w-2.5 rounded-full border-2 border-surface bg-ok-led" />}
    </span>
  );
}

/** 팀장 · 팀원 표지 */
export function RoleBadge({ role }: { role: string }) {
  if (!role) return null;
  return <span className={`shrink-0 rounded-md px-1.5 text-aux font-semibold ${role === "lead" ? "badge-role-metal" : "code-etch text-fg-muted"}`}>{roleName(role)}</span>;
}

/** 겹쳐 놓은 얼굴 자리 (접속 중인 사람 · 함께 보는 사람) */
export function AvatarStack({ people, size = 24, max = 4 }: { people: { email: string; name: string }[]; size?: number; max?: number }) {
  if (!people.length) return null;
  const more = people.length - max;
  return (
    <span className="flex shrink-0 items-center" aria-hidden="true">
      {people.slice(0, max).map((p) => <PersonAvatar key={p.email} name={p.name} size={size} className="-ml-1.5 first:ml-0" />)}
      {more > 0 && <span className="num ml-1 text-aux text-fg-muted">+{more}</span>}
    </span>
  );
}

/** AI 가 한 일의 표시: 사람과 헷갈리지 않게 둥근 네모 + AX 표시. 옆에 적는 이름도 「AX」 다 */
export function AiAvatar({ size = 32, className = "" }: { size?: number; className?: string }) {
  return (
    <span aria-hidden="true" style={{ width: rem(size), height: rem(size) }}
      className={`inline-grid shrink-0 select-none place-items-center rounded-md border border-line-strong bg-surface text-fg-strong ${className}`}>
      <AxMark size={Math.round(size * 0.62)} /></span>
  );
}

/** 이력 한 줄을 만든 쪽의 표시: 사람 · AI · 둘 다 아니면(예약된 정리) 시스템. 이름은 whoText() 로 옆에 쓴다 */
export function ActorAvatar({ row, size = 32 }: { row: Pick<ChangeRow, "actor" | "by_ai" | "via">; size?: number }) {
  const mine = useAccount()?.email;
  if (row.by_ai) return <AiAvatar size={size} />;
  if (row.actor.name || row.via === "slack") return <PersonAvatar name={row.actor.name} size={size} me={!!mine && row.actor.email === mine} />;
  return (
    <span aria-hidden="true" style={{ width: rem(size), height: rem(size) }}
      className="inline-grid shrink-0 place-items-center rounded-md border border-line-strong bg-surface text-fg-muted"><IconSettings className="h-1/2 w-1/2" /></span>
  );
}

/** 얼굴 자리 + 이름. 「누가」 를 쓰는 자리는 모두 이 조각을 쓴다. 이름을 모르면 팀원 목록에서 찾고, 없으면 이메일 앞부분만 쓴다 */
export function PersonTag({ email = "", name = "", size = 20, className = "" }: { email?: string; name?: string; size?: number; className?: string }) {
  const mine = useAccount()?.email;
  const { people } = useTeamNow();
  const id = email.trim().toLowerCase();
  const label = name.trim() || (id === "local" ? "서버 PC" : people.find((p) => p.email === id)?.name || id.split("@")[0]);
  if (!label) return null;
  return (
    <span title={id.includes("@") ? `${label} · ${id}` : undefined} className={`inline-flex min-w-0 max-w-full items-center gap-1.5 align-middle ${className}`}>
      <PersonAvatar name={label} size={size} me={!!id && id === mine} />
      <span className="truncate">{label}</span>
    </span>
  );
}

/** 산출물을 만든 사람. AI 가 만들었으면 시킨 사람을 「요청 OOO」 로 적는다 */
/** 산출물 한 판을 만든 쪽: 시킨 사람을 알면 그 사람, 이력을 남기기 전의 산출물이면 적힌 이름(AI 가 쓴 것은 AX) */
export function AuthorTag({ by, name }: { by?: MadeBy | null; name?: string }) {
  if (by) return <MadeByTag by={by} />;
  const who = authorName(name);
  return who === "AX" ? <span className="inline-flex items-center gap-1.5"><AiAvatar size={20} />AX</span> : <PersonTag name={who} />;
}

export function MadeByTag({ by, className = "" }: { by?: MadeBy | null; className?: string }) {
  if (!by) return null;
  return (
    <span className={`inline-flex min-w-0 max-w-full items-center gap-1 ${className}`}>
      {by.ai && <span className="shrink-0">요청</span>}<PersonTag email={by.email} name={by.name} />{!by.ai && <span className="shrink-0">올림</span>}
    </span>
  );
}

/** Platform 1.9.0: 이메일 → 이름. 모르면 이메일 앞부분. */
export const personName = (people: Record<string, string> | undefined, email?: string) =>
  !email ? "" : people?.[email.toLowerCase()] || email.split("@")[0];

/** 담당자 고르기 (활성 팀원). 이름이 같은 사람이 있을 때만 이메일을 붙인다. 한 번 불러와 페이지 안에서 다시 쓴다. */
let peopleCache: Promise<Person[]> | null = null;
export function useTeamPeople(enabled: boolean) {
  const [people, setPeople] = useState<Person[]>([]);
  useEffect(() => {
    if (!enabled) return;
    peopleCache ??= api.teamPeople().then((r) => r.people).catch(() => { peopleCache = null; return []; });
    peopleCache.then(setPeople);
  }, [enabled]);
  return people;
}
export function OwnerSelect({ value, onChange, people, label = "담당자", className = "" }: {
  value: string; onChange: (email: string) => void; people: Person[]; label?: string; className?: string;
}) {
  return (
    <select className={`input ${className}`} aria-label={label} value={value} onChange={(e) => onChange(e.target.value)}>
      <option value="">담당자 없음</option>
      {value && !people.some((p) => p.email === value) && <option value={value}>{value.split("@")[0]}</option>}
      {people.map((p) => <option key={p.email} value={p.email}>
        {p.name}{people.filter((o) => o.name === p.name).length > 1 ? ` · ${p.email}` : ""}</option>)}
    </select>
  );
}
