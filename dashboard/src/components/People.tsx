// Platform 1.9.0: 달력 · 연간 보기의 담당자 · 작성자 표시와 담당자 고르기
import { useEffect, useState } from "react";
import { api, type Person } from "../api/client";

/** Platform 1.9.0: 이메일 → 이름. 모르면 이메일 앞부분. */
export const personName = (people: Record<string, string> | undefined, email?: string) =>
  !email ? "" : people?.[email.toLowerCase()] || email.split("@")[0];
/** "2026-12-14T09:30:00" → "12/14 09:30" (기록 시각) */
export const stampText = (iso?: string) => {
  if (!iso) return "";
  const d = new Date(iso);
  if (isNaN(d.getTime())) return iso;
  return `${d.getFullYear()}.${d.getMonth() + 1}.${d.getDate()} ${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
};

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
