// Platform 4.87.0 · 팀장 전용 결정 · 지원 · 근거 (5.0 단위 12, ADR 089). 서버는 core/lead_routes.py
//  팀장 주소는 매번 서버가 다시 판정한다(실제 역할 팀장 + 팀 운영 화면 권한). 화면의 메뉴 숨김은 보조일 뿐이다
import { req, type Perm } from "./client";

export type LeadEvidence = { key: string; kind: string; label: string; project_id: string; project_name: string; at: string };
export type LeadDraft = { project_id: string; assignee_email: string; assignee_name: string; title: string; evidence_key: string; due_date: string };
export type LeadItem = {
  key: string; section: "decision" | "shared" | "deadline" | "thin"; section_label: string; title: string; why: string;
  project_id: string; project_name: string; owner_email: string; owner_name: string; evidence: LeadEvidence[]; actions: string[]; draft: LeadDraft | null;
};
export type LeadCount = { value: number; total?: number; label: string; basis: string };
export type LeadConflict = { email: string; name: string; date: string; items: { key: string; title: string; project_name: string }[] };
export type LeadBriefing = {
  week: string; period: { start: string; end: string }; as_of: string; last_change: { change_id?: number; at?: string };
  counts: { decisions: LeadCount; shared: LeadCount; conflicts: LeadCount; weekly: LeadCount };
  items: LeadItem[]; conflicts: LeadConflict[]; sections: { id: string; label: string; count: number }[];
  scope: { projects: number; note: string }; partial: string[];
};
export type MemberEvidence = LeadEvidence & { section: string; status: string; due_date: string; excluded: boolean };
export type LeadSupport = {
  id: string; to_email: string; member_email: string; project_id: string; kind: string; kind_label: string; what: string;
  evidence: { key?: string; label?: string }[]; due_date: string; status: string; status_label: string; answer_due: string;
  answered_at: string; waiting_days: number; created_at: string; project_name?: string;
};
export type MemberCard = {
  email: string; name: string; discipline_label: string;
  assigned: MemberEvidence[]; confirmed: MemberEvidence[]; external: MemberEvidence[]; contribution: MemberEvidence[];
  support: LeadSupport[]; corrected: number; correction_pending: number;
  weekly: { owner: boolean; done: boolean; submitted: number; items: number }; thin: boolean; thin_label: string; questions: string[];
};
export type LeadMembers = { week: string; as_of: string; recent_days: number; members: MemberCard[]; note: string; partial: string[] };
export type LeadCorrection = {
  id: string; member_email: string; evidence_key: string; reason: string; snapshot: Partial<MemberEvidence>; status: string; status_label: string;
  decided_by: string; decision_reason: string; decided_at: string; created_at: string;
};
export type MemberEvidencePage = {
  email: string; name: string; as_of: string; recent_days: number; evidence: MemberEvidence[]; corrections: LeadCorrection[]; excluded_sources: string[]; partial: string[];
};
export type LeadNote = { id: string; member_email: string; body: string; created_at: string };
export type MyLeadEvidence = { email: string; as_of: string; evidence: MemberEvidence[]; corrections: LeadCorrection[]; support: LeadSupport[]; note: string };

const q = (week: string) => (week ? `?week=${encodeURIComponent(week)}` : "");
const enc = encodeURIComponent;

export const leadApi = {
  briefing: (week = "") => req<LeadBriefing>("GET", `/api/lead/briefing${q(week)}`),
  members: (week = "") => req<LeadMembers>("GET", `/api/lead/members${q(week)}`),
  memberEvidence: (email: string, week = "") => req<MemberEvidencePage>("GET", `/api/lead/members/${enc(email)}/evidence${q(week)}`),
  notes: (member = "") => req<{ items: LeadNote[] }>("GET", `/api/lead/notes${member ? `?member_email=${enc(member)}` : ""}`),
  addNote: (member_email: string, body: string, requestId?: string) => req<LeadNote>("POST", "/api/lead/notes", { member_email, body }, requestId),
  deleteNote: (id: string) => req<{ ok: boolean }>("DELETE", `/api/lead/notes/${enc(id)}`),
  support: () => req<{ items: LeadSupport[] }>("GET", "/api/lead/support"),
  addSupport: (body: { to_email: string; member_email?: string; project_id?: string; kind: string; what: string; due_date?: string; evidence?: { key: string; label: string }[] }, requestId?: string) =>
    req<LeadSupport & { repeated?: boolean }>("POST", "/api/lead/support", body, requestId),
  closeSupport: (id: string, status: "done" | "dropped" | "agree_adjusted", note = "") => req<LeadSupport>("POST", `/api/lead/support/${enc(id)}`, { status, note }),
  corrections: () => req<{ items: LeadCorrection[] }>("GET", "/api/lead/corrections"),
  decideCorrection: (id: string, decision: "accepted" | "rejected", reason: string) => req<LeadCorrection>("POST", `/api/lead/corrections/${enc(id)}`, { decision, reason }),
  mine: () => req<MyLeadEvidence>("GET", "/api/me/lead-evidence"),
  requestCorrection: (evidence_key: string, reason: string, requestId?: string) =>
    req<LeadCorrection>("POST", "/api/me/lead-evidence/corrections", { evidence_key, reason }, requestId),
  answerSupport: (id: string, answer: "accepted" | "adjusted", due_date = "") => req<LeadSupport>("POST", `/api/me/lead-support/${enc(id)}`, { answer, due_date }),
};

/** 메뉴를 보일지: 실제 역할 팀장 · 미리보기 아님 · 팀 운영 화면 권한. 서버 판정과 같은 조건 */
export const canLeadDesk = (me: { role?: string; preview?: boolean } | null | undefined, can: (k: Perm) => boolean) =>
  !!me && me.role === "lead" && !me.preview && can("view_team_operations");
