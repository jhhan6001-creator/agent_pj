// Platform 1.9.0: 달력 · 연간 보기의 담당자 · 작성자 표시와 담당자 고르기
// Platform 4.28.0: 사람을 늘 같은 모양으로 — 동그란 얼굴 자리(이름 두 글자) + 이름. 나는 짙은 바탕, AI 는 둥근 네모
import { useEffect, useState } from "react";
import { api, type MadeBy, type Person } from "../api/client";
import { useAccount } from "../hooks/useAccount";
import { useTeamNow } from "../lib/teamNow";
import { EngineGlyph } from "./AiSignals";

export const roleName = (role?: string) => (role === "lead" ? "팀장" : role === "member" ? "팀원" : role || "");

/** 동그라미에 넣을 글자. 한글 이름은 뒤 두 글자(한지호 → 지호), 영문은 머리글자. 직함이 붙어 있으면(한지호 책임) 이름만 본다 */
export function initials(name: string, count: 1 | 2): string {
  const words = name.trim().split(/[\s._-]+/).filter(Boolean);
  if (!words.length) return "?";
  if (/[가-힣]/.test(words[0])) {
    const full = words[0].length > 1 ? words[0] : words.slice(0, 2).join("");
    return count === 2 ? full.slice(-2) : full.slice(0, 1);
  }
  const letters = words.length > 1 ? words[0][0] + words[words.length - 1][0] : words[0].slice(0, 2);
  return letters.slice(0, count).toUpperCase();
}

const rem = (px: number) => `${px / 15}rem`; // 글자 크기 「크게」 에서 함께 커진다

/** 사람 표시. 옆에 이름을 함께 쓴다(그래서 화면 낭독기에는 읽히지 않는다). online: 초록 점 */
export function PersonAvatar({ name, size = 32, me = false, online = false, className = "" }: {
  name: string; size?: number; me?: boolean; online?: boolean; className?: string;
}) {
  return (
    <span aria-hidden="true" style={{ width: rem(size), height: rem(size) }}
      className={`relative inline-grid shrink-0 select-none place-items-center rounded-full border text-aux font-semibold leading-none ${
        me ? "border-fg bg-fg text-surface" : "border-line-strong bg-surface text-fg-secondary"} ${className}`}>
      {initials(name, size >= 32 ? 2 : 1)}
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

/** AI 가 한 일의 표시: 사람과 헷갈리지 않게 둥근 네모 + 코어 엔진 그림 */
export function AiAvatar({ size = 32, className = "" }: { size?: number; className?: string }) {
  return (
    <span aria-hidden="true" style={{ width: rem(size), height: rem(size) }}
      className={`inline-grid shrink-0 place-items-center rounded-lg border border-line-strong bg-surface ${className}`}>
      <EngineGlyph size={Math.round(size * 0.62)} active={false} />
    </span>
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

/** 담당자 고르기 (활성 팀원). 한 번 불러와 페이지 안에서 다시 쓴다. */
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
      {people.map((p) => <option key={p.email} value={p.email}>{p.name} · {p.email}</option>)}
    </select>
  );
}
