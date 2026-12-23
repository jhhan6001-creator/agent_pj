import { PcFiles } from "../components/PcFiles";
// 탭 3: 목표 · 입력자료 · 산출물 — 과제 핵심 목표 편집 + 목표 대비 결과 표 + PPT 슬라이드 보기 + 산출물 원문 + 승인 버튼 (3.5.0: 화면 말은 쉬운 말로)
import { RefinementHistory } from "../components/RefinementHistory";
import { ProviderMark } from "../components/ProviderMark";
import { useCallback, useEffect, useRef, useState } from "react";
import { ClaimReport } from "../components/ClaimBadge";
import { ChevronLeft, ChevronRight, Save, Trash2 } from "lucide-react";
import { IconApprove, IconCompare, IconDownload, IconEdit, IconReport, IconSheet, IconSlides, IconTarget, IconUpload } from "../components/icons/AxIcons";
import { OpticalPrism } from "../components/fx";
import {
  api, ApiError, fmtKrw, fmtTime, type ArtifactBundle, type Charter, type CharterConflictItem, type EvidenceNotice,
  type Project, type ProjectInputItem, type SpecDiff,
} from "../api/client";
import SlackDeliveryBar from "../components/SlackDeliveryBar";
import { useIsMobile } from "../hooks/useIsMobile";
import MobileSlideViewer from "../components/MobileSlideViewer";
import { useAuth } from "../context/AuthContext";
import { Card, Empty } from "../components/ui";
import EngineeringStudio, { isLabSheet } from "../components/EngineeringStudio";
import AiPulseBanner from "../components/AiPulseBanner";
import { RevisionReviewButton } from "../components/RevisionReview";
import { HistoryButton } from "../components/ChangeHistory";
import { PersonTag, MadeByTag } from "../components/People";
import { ask } from "../lib/ask";

const DIFF_LABEL: Record<string, string> = { OK: "적합", WARNING: "주의", CONFLICT: "기준 초과" };
/** 3.5.0: 파일 이름으로 입력물 분류 짐작 (분류를 「기타」로 두고 올렸을 때) */
export function guessInputCategory(name: string): string {
  const n = name.toLowerCase();
  if (/\.(sch|brd|kicad_sch|kicad_pcb|dsn|pcbdoc|schdoc)$/.test(n) || /(회로|schematic|bom|pcb)/.test(n)) return "circuit";
  if (/\.(step|stp|stl|igs|iges|dwg|dxf|sldprt|sldasm|x_t)$/.test(n) || /(도면|drawing|cad|스펙|spec)/.test(n)) return "drawing";
  if (/\.(jpg|jpeg|png|heic|webp|gif)$/.test(n) || /(기구|사진|photo)/.test(n)) return "mechanical";
  if (/\.(csv|xlsx|xls)$/.test(n) || /(시험|측정|test|data)/.test(n)) return "test_data";
  if (/\.(pdf)$/.test(n) || /(논문|특허|paper|patent)/.test(n)) return "paper";
  return "other";
}

const INPUT_CATS: [string, string][] = [
  ["circuit", "회로도 · BOM"],
  ["mechanical", "기구물 · 사진"],
  ["drawing", "설계도 · CAD · 스펙"],
  ["paper", "논문 · 특허 · 근거"],
  ["test_data", "시험 · 측정 데이터"],
  ["other", "기타 참고 자료"],
];

interface Props {
  projectId: string;
  project?: Project;
  tick: number;
  toast: (t: string, tone?: "info" | "ok" | "err") => void;
}

const DIFF_CLS = {
  OK: "border-ok-icon/60 bg-ok-tint text-ok",
  WARNING: "border-warn-icon/60 bg-warn-tint text-warn",
  CONFLICT: "border-danger-icon bg-danger-tint text-danger",
};

type CharterForm = { hyp: string; budget: string; weeks: string; reg: string; kpis: string };
const CHARTER_LABEL: Record<string, string> = {
  core_hypothesis: "핵심 가설", proto_budget_krw: "시제품 예산", target_demo_weeks: "시연 목표",
  regulatory_boundary: "규제 경계", success_kpis: "성공 KPI",
};
const kpiText = (k: Record<string, any> | null | undefined) => Object.entries(k ?? {}).map(([a, b]) => `${a}=${b}`).join("\n");
const formOf = (c: Charter): CharterForm => ({
  hyp: c.core_hypothesis ?? "", budget: c.proto_budget_krw?.toString() ?? "", weeks: c.target_demo_weeks?.toString() ?? "",
  reg: c.regulatory_boundary ?? "", kpis: kpiText(c.success_kpis),
});
const showVal = (field: string, v: any) => {
  if (v === null || v === undefined || v === "") return "-";
  if (field === "proto_budget_krw" && typeof v === "number") return fmtKrw(v);
  if (field === "target_demo_weeks") return `${v}주`;
  if (field === "success_kpis") return kpiText(v).replace(/\n/g, ", ") || "-";
  return String(v);
};

function CharterEditor({ projectId, charter, toast, onSaved, tick }: {
  projectId: string; charter: Charter; toast: Props["toast"]; onSaved: () => void; tick: number;
}) {
  const canEdit = useAuth().can("approve_gates");
  const [edit, setEdit] = useState(false);
  // 1.21: 편집을 시작한 시점의 헌장(base). 실시간 갱신이 와도 입력 중인 값은 덮어쓰지 않는다
  const [base, setBase] = useState<Charter | null>(null);
  const [form, setForm] = useState<CharterForm>(formOf(charter));
  const [conflicts, setConflicts] = useState<CharterConflictItem[]>([]);
  const [deliveryTick, setDeliveryTick] = useState(0);

  const start = () => {
    setBase(charter);
    setForm(formOf(charter));
    setConflicts([]);
    setEdit(true);
  };
  const cancel = () => {
    setEdit(false);
    setBase(null);
    setConflicts([]);
  };
  const changedOutside = !!base && edit && JSON.stringify(base) !== JSON.stringify(charter);

  const save = async () => {
    if (!base) return;
    const kpis: Record<string, string | number> = {};
    for (const line of form.kpis.split("\n")) {
      const [k, ...rest] = line.split("=");
      if (!k?.trim()) continue;
      const v = rest.join("=").trim();
      kpis[k.trim()] = v !== "" && !isNaN(Number(v)) ? Number(v) : v;
    }
    const next: Partial<Charter> = {
      core_hypothesis: form.hyp,
      proto_budget_krw: form.budget ? Number(form.budget.replace(/,/g, "")) : null,
      target_demo_weeks: form.weeks ? Number(form.weeks) : null,
      regulatory_boundary: form.reg,
      success_kpis: kpis,
    };
    // 내가 바꾼 항목만 보낸다 → 다른 사람이 같은 시각에 다른 항목을 저장해도 서로 지우지 않는다
    const mine = Object.fromEntries(Object.entries(next).filter(
      ([k, v]) => JSON.stringify(v ?? null) !== JSON.stringify((base as any)[k] ?? null))) as Partial<Charter>;
    if (Object.keys(mine).length === 0) {
      toast("변경된 항목이 없습니다.", "ok");
      cancel();
      return;
    }
    try {
      const res = await api.putCharter(projectId, mine, base);
      const n = Object.keys(res.changed).length;
      const st = res.slack_delivery?.status;
      if (st === "failed") {
        toast(`헌장 ${n}개 항목을 저장했습니다. Slack 알림은 전송하지 못했습니다.`, "err");
        setDeliveryTick((x) => x + 1);
      } else {
        toast(n ? `헌장 ${n}개 항목을 저장했습니다${st === "sent" ? " (Slack 알림 전송)" : ""}.` : "변경된 항목이 없습니다.", "ok");
      }
      cancel();
      onSaved();
    } catch (e: any) {
      if (e instanceof ApiError && e.status === 409 && e.detail?.conflicts) {
        // 같은 항목을 다른 사람이 먼저 저장 → 현재 값 / 내 입력을 나란히 보여 주고, 다시 저장하면 내 입력으로 확정
        setConflicts(e.detail.conflicts as CharterConflictItem[]);
        setBase(e.detail.charter as Charter);
        toast("다른 사람이 같은 항목을 먼저 저장했습니다. 현재 값과 내 입력을 확인해 주세요.", "err");
        return;
      }
      toast(`헌장 저장 실패: ${e.message}`, "err");
    }
  };

  const useCurrent = (c: CharterConflictItem) => {
    const f = formOf({ ...charter, [c.field]: c.current } as Charter);
    const key = ({ core_hypothesis: "hyp", proto_budget_krw: "budget", target_demo_weeks: "weeks",
      regulatory_boundary: "reg", success_kpis: "kpis" } as Record<string, keyof CharterForm>)[c.field];
    if (key) setForm((x) => ({ ...x, [key]: f[key] }));
    setConflicts((xs) => xs.filter((x) => x.field !== c.field));
  };

  return (
    <Card title="과제 핵심 목표 · 기준" icon={<IconTarget className="h-4 w-4 text-fg-muted" />}
      right={edit ? (
        <>
          <button className="btn-ghost py-1" onClick={cancel}>취소</button>
          <button className="btn-primary py-1" onClick={save}><Save className="h-4 w-4" />{conflicts.length ? "내 입력으로 저장" : "저장 + Slack 알림"}</button>
        </>
      ) : <>
        <HistoryButton entity="project" id={projectId} title="과제 핵심 목표 · 기준" className="btn-quiet" />
        {canEdit && <button className="btn-ghost" onClick={start}><IconEdit className="h-4 w-4" />수정</button>}
      </>}>
      <SlackDeliveryBar projectId={projectId} tick={tick + deliveryTick} toast={toast} />
      {edit && conflicts.length > 0 && (
        <div className="mx-4 mt-3 space-y-1.5 rounded-lg border border-warn-icon/50 bg-warn-tint/40 p-3 text-xs text-warn">
          <div className="font-medium">같은 항목을 다른 사람이 먼저 저장했습니다.</div>
          {conflicts.map((c) => (
            <div key={c.field} className="flex flex-wrap items-center gap-2">
              <span className="w-20 shrink-0 text-warn">{CHARTER_LABEL[c.field] ?? c.field}</span>
              <span>현재 값 <b>{showVal(c.field, c.current)}</b></span>
              <span>· 내 입력 <b>{showVal(c.field, c.mine)}</b></span>
              <button className="btn-ghost py-0.5 text-xs" onClick={() => useCurrent(c)}>현재 값 유지</button>
            </div>
          ))}
        </div>
      )}
      {edit && changedOutside && conflicts.length === 0 && (
        <div className="mx-4 mt-3 text-xs text-fg-muted">편집 중 다른 사람이 헌장을 저장했습니다. 저장 시 내가 바꾼 항목만 반영하고, 같은 항목이면 비교 화면을 보여 드립니다.</div>
      )}
      {edit ? (
        <div className="grid gap-3 p-4 md:grid-cols-2">
          <div className="md:col-span-2"><label className="label">핵심 가설</label>
            <textarea className="input h-16" value={form.hyp} onChange={(e) => setForm({ ...form, hyp: e.target.value })} /></div>
          <div><label className="label">시제품 예산 (원)</label>
            <input className="input" value={form.budget} onChange={(e) => setForm({ ...form, budget: e.target.value })} placeholder="20000000" /></div>
          <div><label className="label">시연 목표 (주)</label>
            <input className="input" value={form.weeks} onChange={(e) => setForm({ ...form, weeks: e.target.value })} placeholder="8" /></div>
          <div><label className="label">성공 KPI (한 줄에 이름=값)</label>
            <textarea className="input h-20 font-mono text-xs" value={form.kpis} onChange={(e) => setForm({ ...form, kpis: e.target.value })} placeholder={"피부온도_℃=42\n탄력개선_%=10"} /></div>
          <div><label className="label">규제 경계</label>
            <textarea className="input h-20" value={form.reg} onChange={(e) => setForm({ ...form, reg: e.target.value })} /></div>
        </div>
      ) : (
        <div className="grid gap-3 p-4 text-sm md:grid-cols-4">
          <div className="md:col-span-4"><div className="label">핵심 가설</div><div className="text-fg">{charter.core_hypothesis || "-"}</div></div>
          <div><div className="label">시제품 예산</div><div className="text-lg font-semibold text-fg-strong">{charter.proto_budget_krw ? fmtKrw(charter.proto_budget_krw) : "-"}</div></div>
          <div><div className="label">시연 목표</div><div className="text-lg font-semibold text-fg-strong">{charter.target_demo_weeks ? `${charter.target_demo_weeks}주` : "-"}</div></div>
          <div><div className="label">성공 KPI</div>
            <div className="space-y-0.5 text-xs text-fg-secondary">{Object.entries(charter.success_kpis ?? {}).map(([k, v]) => <div key={k}>{k}: {String(v)}</div>)}{Object.keys(charter.success_kpis ?? {}).length === 0 && "-"}</div></div>
          <div><div className="label">규제 경계</div><div className="text-xs text-fg-secondary">{charter.regulatory_boundary}</div></div>
        </div>
      )}
    </Card>
  );
}

function EvidenceNotices({ notices }: { notices?: EvidenceNotice[] }) {
  if (!notices?.length) return null;
  return (
    <div className="mb-3 space-y-1 rounded-lg border border-line-strong bg-surface/60 p-2.5 text-xs text-fg-secondary not-prose">
      {notices.map((n, i) => (
        <div key={i} className={n.kind === "value_changed" ? "text-warn" : ""}
          title={n.names?.join(", ")}>
          {n.kind === "value_changed" ? "인용 근거 " : ""}{n.text}
        </div>
      ))}
      <div className="text-fg-subtle">원문은 작성 당시 그대로입니다.</div>
    </div>
  );
}

export default function ArtifactStudio({ projectId, project, tick, toast }: Props) {
  const { can } = useAuth();
  const canGate = can("approve_gates");
  const mobile = useIsMobile();
  const [diff, setDiff] = useState<SpecDiff | null>(null);
  const [bundle, setBundle] = useState<ArtifactBundle | null>(null);
  // 1.16.0: 실험 셋팅 시트(*_lab_setup.xlsx)가 WBS 다운로드 단추에 잡히지 않게 WBS 만 고른다
  const wbs = bundle?.files.find((f) => f.kind === "xlsx" && !isLabSheet(f)) ?? null;
  const [slide, setSlide] = useState(0);
  const [openArt, setOpenArt] = useState<string>("");
  const [feedback, setFeedback] = useState("");
  const [busy, setBusy] = useState(false);
  const [inputs, setInputs] = useState<ProjectInputItem[]>([]);
  const [inCat, setInCat] = useState("circuit");
  const [inMemo, setInMemo] = useState("");
  const [uploading, setUploading] = useState(false);
  const [aiStarting, setAiStarting] = useState("");
  const fileRef = useRef<HTMLInputElement>(null);

  const loadInputs = useCallback(() => {
    if (!projectId) return;
    api.projectInputs(projectId).then((r) => setInputs(r.items || [])).catch(() => undefined);
  }, [projectId]);

  // 3.5.0: 여러 파일 한 번에 · 끌어다 놓기. 파일 종류로 분류를 짐작하되 고른 분류가 「기타」가 아니면 그것을 쓴다
  const handleUploadInputs = async (files: File[]) => {
    if (!files.length) return;
    setUploading(true);
    let ok = 0;
    try {
      for (const file of files) {
        try {
          await api.uploadProjectInput(projectId, file, inCat === "other" ? guessInputCategory(file.name) : inCat, inMemo.trim());
          ok += 1;
        } catch (e: any) { toast(`'${file.name}': ${e.message}`, "err"); }
      }
      if (ok) {
        setInMemo("");
        toast(ok === 1 ? `'${files[0].name}'을 과제 자료함에 올렸습니다. PDF · PPT · 글 파일은 AI가 읽고 리서치 · 설계에 씁니다.`
          : `${ok}개 파일을 과제 자료함에 올렸습니다.`, "ok");
      }
      loadInputs();
    } finally { setUploading(false); }
  };
  const [dragOver, setDragOver] = useState(false);

  const triggerStageAi = async (label: string, prompt: string) => {
    setAiStarting(label);
    try {
      await api.command(projectId, prompt);
      toast(`${label} 작업을 시작했습니다. 완료되면 이 화면에 산출물이 자동으로 나타납니다.`, "ok");
    } catch (e: any) { toast(e.message, "err"); } finally { setAiStarting(""); }
  };

  const load = useCallback(async () => {
    if (!projectId) return;
    try {
      const [d, b] = await Promise.all([api.specDiff(projectId), api.artifacts(projectId)]);
      setDiff(d);
      setBundle((prev) => {
        // 1.22.0: 새 PPT 판본이 들어오면 바뀐 첫 장부터 보여준다
        if (b.deck_ref && prev?.deck_ref?.artifact_id !== b.deck_ref.artifact_id && b.changed_slides?.length) {
          const i = b.slides.findIndex((x) => x.slide_no === b.changed_slides![0]);
          if (i >= 0) setSlide(i);
        }
        return b;
      });
    } catch (e) {
      console.warn(e);
    }
  }, [projectId]);
  useEffect(() => {
    setSlide(0);
    setOpenArt("");
  }, [projectId]);
  useEffect(() => {
    load();
    loadInputs();
  }, [load, loadInputs, tick]);

  if (!projectId) return <Empty>과제를 선택하세요.</Empty>;

  const gate = bundle?.gate;
  const canApprove = !!gate && gate.kind !== "stage_input" && !project?.busy;
  const slides = bundle?.slides ?? [];
  const cur = slides[Math.min(slide, slides.length - 1)];
  const latest = (bundle?.artifacts ?? []).filter((a) => a.is_latest);
  const shown = latest.find((a) => a.artifact_id === openArt) ?? latest[0];

  const approve = async () => {
    setBusy(true);
    try {
      const r = await api.approve(projectId);
      toast(`승인했습니다${r.slack_delivery?.status === "queued" ? ". Slack 스레드 알림을 보내는 중입니다" : ""}. 다음 단계를 실행합니다.`, "ok");
    } catch (e: any) {
      toast(`승인 실패: ${e.message}`, "err");
    } finally {
      setBusy(false);
    }
  };
  const revise = async () => {
    if (!feedback.trim()) return;
    setBusy(true);
    try {
      await api.revise(projectId, feedback.trim());
      toast("수정 요청을 보냈습니다. 에이전트가 다시 작업합니다.", "ok");
      setFeedback("");
    } catch (e: any) {
      toast(`수정 요청 실패: ${e.message}`, "err");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className={`space-y-5 ${mobile ? "" : "pb-24"}`}>
      {(aiStarting || project?.busy) && <AiPulseBanner title={aiStarting ? `${aiStarting} 실행을 요청하는 중` : "AI가 이 과제 산출물을 만드는 중"}
        detail="AI 에이전트가 과제 목표와 입력 자료를 읽고 산출물을 만들고 있습니다. 끝나면 아래 산출물 원문에 바로 나타납니다." />}

      {/* Engine 3.4.0: 과제 입력물 통합 함 (회로도 · 기구물 사진 · 설계도 · 논문 근거) */}
      <Card
        title="과제 입력 자료함 (회로도 · 기구물 사진 · 설계도 · 논문·근거)"
        icon={<IconUpload className="h-4 w-4 text-accent-icon" />}
        right={<span className="text-xs font-normal text-fg-muted">총 {inputs.length}건 · AI 설계·리서치 시 자동 참조</span>}
      >
        <div className="space-y-3 p-4 text-sm">
          <div className={`grid gap-2 rounded-xl border border-dashed p-3 transition-colors md:grid-cols-[170px_1fr_auto] ${dragOver ? "border-accent-line bg-brand/[0.08]" : "border-accent-line/35 bg-brand/[0.03]"}`}
            onDragOver={(e) => { e.preventDefault(); setDragOver(true); }} onDragLeave={() => setDragOver(false)}
            onDrop={(e) => { e.preventDefault(); setDragOver(false); handleUploadInputs(Array.from(e.dataTransfer.files || [])); }}>
            <select className="input h-9 text-xs" value={inCat} onChange={(e) => setInCat(e.target.value)} aria-label="자료 분류">
              {INPUT_CATS.map(([k, lbl]) => <option key={k} value={k}>{lbl}</option>)}
            </select>
            <input className="input h-9 text-xs" value={inMemo} onChange={(e) => setInMemo(e.target.value)}
              placeholder="자료 설명 메모 (예: 은사 전극 통전 기구 초안 도면 v1 / 항균 시험 논문 PDF)" />
            <button type="button" className="btn-primary h-9 text-xs" disabled={uploading} onClick={() => fileRef.current?.click()}>
              <IconUpload className="h-3.5 w-3.5" />{uploading ? "올리는 중…" : "자료 올리기"}
            </button>
            <input ref={fileRef} type="file" multiple className="sr-only" onChange={(e) => {
              handleUploadInputs(Array.from(e.target.files || []));
              e.target.value = "";
            }} />
            <p className="text-meta text-fg-subtle md:col-span-3">여러 파일을 한 번에 고르거나 이 칸에 끌어다 놓으세요 (25MB 이하). 분류를 「기타」로 두면 파일 종류로 알아서 나눕니다.</p>
          </div>
          {inputs.length === 0 ? (
            <p className="text-xs text-fg-muted">
              내가 만든 회로도, 기구물 사진, 3D 도면, 논문 PDF, 시험 CSV를 올려두면 과제 자료로 통합 관리되고 AI가 설계·검토할 때 근거로 바로 활용합니다.
            </p>
          ) : (
            <ul className="grid gap-2 md:grid-cols-2">
              {inputs.map((inp) => (
                <li key={inp.id} className="flex items-start gap-2.5 rounded-xl border border-line bg-surface px-3.5 py-2.5 text-xs">
                  <IconReport className="mt-0.5 h-4 w-4 shrink-0 text-accent-icon" />
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="rounded bg-brand/15 px-1.5 py-0.5 text-meta font-semibold text-accent">{inp.category_label}</span>
                      <a href={inp.url_path} target="_blank" rel="noreferrer" className="truncate font-semibold text-fg-strong hover:underline">
                        {inp.original_name}
                      </a>
                    </div>
                    {inp.material && (inp.material.status === "unread"
                      ? <p className="text-warn">원본 보관 · 내용 판독 불가</p>
                      : <details className="mt-1 break-words text-fg-secondary">
                          <summary className="cursor-pointer text-accent">자동 추출 · 미확정 {inp.material.range}</summary>
                          {Object.entries(inp.material.measurements).map(([label, v]) =>
                            <div key={label}>{label} {v.value} · {v.cell}</div>)}
                          <p className="whitespace-pre-wrap">{inp.material.excerpt}</p>
                        </details>)}
                    {inp.memo && <p className="mt-0.5 text-fg-secondary">{inp.memo}</p>}
                    <div className="mt-0.5 flex flex-wrap items-center gap-x-1.5 text-meta text-fg-subtle">
                      <PersonTag email={inp.uploaded_by} name={inp.uploaded_by_name} className="text-fg-secondary" />
                      <span>{fmtTime(inp.created_at)} · {Math.max(1, Math.round(inp.size_bytes / 1024))}KB</span>
                      {inp.ai_status_label && (
                        <span className={`inline-flex items-center gap-1 rounded px-1.5 ${inp.ai_status === "indexing" ? "text-accent" : inp.ai_status === "failed" ? "text-danger" : inp.ai_status === "stored" ? "text-fg-muted" : "text-ok"}`}>
                          {inp.ai_status === "indexing" && <span className="led" data-tone="run" aria-hidden />}{inp.ai_status_label}
                        </span>
                      )}
                    </div>
                  </div>
                  <button type="button" className="text-fg-subtle hover:text-danger" aria-label="입력물 삭제" onClick={async () => {
                    if (!(await ask({ title: `「${inp.original_name}」 자료를 삭제할까요?`, body: "이 과제의 입력자료 목록과 AI가 읽는 근거에서 빠집니다.", ok: "삭제", danger: true }))) return;
                    try { await api.deleteProjectInput(projectId, inp.id); loadInputs(); }
                    catch (e: any) { toast(e.message, "err"); }
                  }}><Trash2 className="h-3.5 w-3.5" /></button>
                </li>
              ))}
            </ul>
          )}
        </div>
      </Card>

      {/* 산출물 아직 없을 때: 생성 시점 안내 & 원클릭 적극 서포팅 바 */}
      {latest.length === 0 && (
        <Card title="AI 산출물은 언제 만들어지나요? · 바로 시작하기" icon={<OpticalPrism size={16} state={project?.busy || aiStarting ? "thinking" : "idle"} className="text-accent-icon" />}>
          <div className="space-y-3 p-4 text-sm">
            <p className="text-xs leading-relaxed text-fg-secondary">
              산출물(리서치 보고서 · 회로/기구/펌웨어 설계안 · BOM · 결과 발표 PPT)은 아래 버튼을 눌러 <b>개발 단계 AI를 실행</b>하면 자동으로 이곳에 생성되어 쌓입니다.
              위 <b>입력 자료함</b>에 참고 자료를 먼저 올려두면 훨씬 정확한 설계안이 나옵니다.
            </p>
            <div className="flex flex-wrap gap-2">
              <button type="button" className="btn-primary text-xs" disabled={!!project?.busy || !!aiStarting}
                onClick={() => triggerStageAi("심층 리서치", "이 과제의 핵심 기술, 문헌 근거, 특허 회피 포인트를 심층 리서치해서 보고서로 정리해줘.")}>
                <OpticalPrism size={14} />1. 심층 리서치 시작
              </button>
              <button type="button" className="btn-ghost text-xs border-accent-line/40 text-accent" disabled={!!project?.busy || !!aiStarting}
                onClick={() => triggerStageAi("HW·FW·ME 통합 설계", "과제 개요와 입력 자료를 바탕으로 HW(전력·회로·BOM), ME(기구·소재·방열), FW(제어·안전 인터락) 통합 구현 설계 청사진을 작성해줘.")}>
                <OpticalPrism size={14} />2. HW · FW · ME 통합 설계 시작
              </button>
              <button type="button" className="btn-ghost text-xs" disabled={!!project?.busy || !!aiStarting}
                onClick={() => triggerStageAi("발표 PPT 초안", "지금까지의 과제 개요, 리서치, 설계 내용을 정리해 경영진 보고용 제안서 및 PPT 초안을 작성해줘.")}>
                <IconSlides className="h-3.5 w-3.5" />3. 보고서 · PPT 초안 만들기
              </button>
            </div>
          </div>
        </Card>
      )}

      {diff && <CharterEditor projectId={projectId} charter={diff.charter} toast={toast} onSaved={load} tick={tick} />}

      <div className="grid gap-5 2xl:grid-cols-2">
        <Card title="목표 대비 현재 검토 수치 비교" icon={<IconCompare className="h-4 w-4 text-fg-muted" />}
          right={diff && (
            <div className="flex gap-1.5 text-xs font-normal">
              {(["OK", "WARNING", "CONFLICT"] as const).map((s) => (
                <span key={s} className={`rounded-full border px-2 ${DIFF_CLS[s]}`}>{DIFF_LABEL[s]} {diff.summary[s] ?? 0}</span>
              ))}
            </div>
          )}>
          {!diff || (diff.rows.length === 0 && diff.other_metrics.length === 0) ? (
            <Empty>위에서 리서치·설계 AI를 실행해 산출물이 생기면, 목표 수치와 추정치를 여기서 자동 비교합니다.</Empty>
          ) : (
            <div className="max-h-[520px] overflow-auto">
              <table className="w-full max-md:min-w-[36rem]">
                <thead className="sticky top-0 bg-surface">
                  <tr><th className="th">담당 에이전트</th><th className="th">검토 항목</th><th className="th">현재 추정치</th><th className="th">목표 기준</th><th className="th">판정</th></tr>
                </thead>
                <tbody>
                  {diff.rows.map((r, i) => (
                    <tr key={i} className={`border-t border-line ${r.status === "CONFLICT" ? "bg-danger-tint/30" : ""}`}>
                      <td className="td text-xs text-fg-muted">{r.agent}</td>
                      <td className="td text-xs">{r.metric}</td>
                      <td className="td font-mono text-xs">{typeof r.estimate === "number" && r.estimate >= 10000 ? fmtKrw(r.estimate) : String(r.estimate)}</td>
                      <td className="td text-xs"><div className="text-fg-muted">{r.target_label}</div>
                        <div className="font-mono">{typeof r.target === "number" && r.target >= 10000 ? fmtKrw(r.target) : String(r.target)}</div></td>
                      <td className="td"><span className={`rounded border px-1.5 py-0.5 text-xs font-semibold ${DIFF_CLS[r.status]}`}>{DIFF_LABEL[r.status] || r.status}</span>
                        {r.note && <div className="mt-0.5 text-xs text-fg-muted">{r.note}</div>}</td>
                    </tr>
                  ))}
                  {diff.other_metrics.map((r, i) => (
                    <tr key={`o${i}`} className="border-t border-line/50 text-fg-muted">
                      <td className="td text-xs">{r.agent}</td>
                      <td className="td text-xs">{r.metric}</td>
                      <td className="td font-mono text-xs">{String(r.estimate)}</td>
                      <td className="td text-xs text-fg-muted">목표 기준 미지정</td>
                      <td className="td text-xs text-fg-muted">참고</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>

        <Card title="PPT 슬라이드 뷰어" icon={<IconSlides className="h-4 w-4 text-fg-muted" />}
          right={slides.length > 0 && <span className="text-xs font-normal text-fg-muted">{Math.min(slide, slides.length - 1) + 1} / {slides.length}</span>}>
          {slides.length === 0 || !cur ? (
            <Empty>결과 PPT가 만들어지면 슬라이드 그림을 여기서 바로 넘겨 볼 수 있습니다. PPT는 「3. 보고서 · PPT 초안 만들기」를 누르거나 기술 검토 뒤 팀장이 승인하면 만들어집니다.</Empty>
          ) : mobile ? (
            <div className="p-3"><MobileSlideViewer projectId={projectId} slides={slides} toast={toast} canMemo={can("view_artifacts")} deckRef={bundle?.deck_ref} changedSlides={bundle?.changed_slides} /></div>
          ) : (
            <div className="p-4">
              <div className="relative flex aspect-video items-center justify-center overflow-hidden rounded-lg bg-canvas">
                {cur.image_url ? (
                  <img src={cur.image_url} alt={`slide ${cur.slide_no}`} className="h-full w-full object-contain" />
                ) : (
                  <div className="p-6 text-center">
                    <div className="text-lg font-semibold text-fg-strong">{cur.title}</div>
                    <ul className="mt-3 space-y-1 text-sm text-fg-secondary">{(cur.bullets ?? []).map((b, i) => <li key={i}>• {b}</li>)}</ul>
                    <div className="mt-4 text-xs text-fg-muted">(이 PC 에서는 슬라이드 이미지 렌더링이 없어 텍스트로 표시합니다)</div>
                  </div>
                )}
                <button aria-label="이전 슬라이드" className="absolute left-2 top-1/2 -translate-y-1/2 rounded-full bg-surface/80 p-1.5 hover:bg-surface-subtle disabled:opacity-30"
                  disabled={slide <= 0} onClick={() => setSlide((s) => s - 1)}><ChevronLeft className="h-5 w-5" /></button>
                <button aria-label="다음 슬라이드" className="absolute right-2 top-1/2 -translate-y-1/2 rounded-full bg-surface/80 p-1.5 hover:bg-surface-subtle disabled:opacity-30"
                  disabled={slide >= slides.length - 1} onClick={() => setSlide((s) => s + 1)}><ChevronRight className="h-5 w-5" /></button>
              </div>
              <div className="mt-2 flex gap-1.5 overflow-x-auto pb-1">
                {slides.map((s, i) => (
                  <button key={i} onClick={() => setSlide(i)} title={bundle?.changed_slides?.includes(s.slide_no) ? "직전 판본 대비 바뀐 장" : undefined}
                    className={`relative h-12 w-20 shrink-0 overflow-hidden rounded border ${i === slide ? "border-line-control" : bundle?.changed_slides?.includes(s.slide_no) ? "border-warn-icon/70" : "border-line-strong"} bg-canvas text-xs text-fg-muted`}>
                    {s.image_url ? <img src={s.image_url} className="h-full w-full object-cover" /> : s.slide_no}
                    {bundle?.changed_slides?.includes(s.slide_no) && <span className="absolute left-0 top-0 bg-warn-tint px-1 text-meta text-warn">변경</span>}
                  </button>
                ))}
              </div>
              <div className="mt-3">
                <div className="label">발표 노트 / 예상 Q&A</div>
                <div className="min-h-12 whitespace-pre-wrap rounded-lg bg-canvas p-3 text-sm text-fg-secondary">{cur.notes || "(노트 없음)"}</div>
              </div>
            </div>
          )}
        </Card>
      </div>

      {/* 1.16.0 Engine 2.4 공학 스튜디오: 회로도 줌 뷰어 · 웹 시뮬레이터 미리보기 · 실험 셋팅 시트 */}
      <EngineeringStudio files={bundle?.files ?? []} />
      <PcFiles key={projectId} pid={projectId} files={bundle?.files ?? []} />

      <Card title="산출물 원문" icon={<IconReport className="h-4 w-4 text-fg-muted" />}>
        {latest.length === 0 ? (
          <Empty art="artifacts">아직 검증된 산출물이 없습니다.</Empty>
        ) : (
          <div className="grid md:grid-cols-[260px_1fr]">
            <div className="max-h-[600px] overflow-y-auto border-r border-line p-2">
              {latest.map((a) => (
                <button key={a.artifact_id} onClick={() => setOpenArt(a.artifact_id)}
                  className={`mb-1 w-full rounded-lg px-3 py-2 text-left text-sm ${shown?.artifact_id === a.artifact_id ? "bg-surface/40 text-fg-strong" : "hover:bg-surface-subtle"}`}>
                  <div className="font-medium">{a.author.name} <span className="text-xs text-fg-muted">v{a.version}</span></div>
                  <div className="line-clamp-2 text-xs text-fg-muted">{a.summary.headline}</div>
                  {a.prl && <div className="text-xs text-accent">PRL {a.prl.level}/5 {a.prl.next && `· 다음: ${a.prl.next}`}</div>}
                  <div className="mt-0.5 flex items-center gap-1 text-xs text-fg-muted">{a.status} · <ProviderMark provider={a.author_model || ""} size={14} />{a.author_model} · {fmtTime(a.created_at)}</div>
                  <MadeByTag by={a.made_by} className="mt-0.5 text-xs text-fg-muted" />
                  {a.release && <div className="text-xs text-fg-muted" title={a.release.build || undefined}>등록 당시 Platform v{a.release.platform_version} · AX Engine v{a.release.engine_version}</div>}
                </button>
              ))}
            </div>
            <div className="markdown max-h-[600px] overflow-y-auto p-5">
              {shown && <div className="mb-3 flex flex-wrap items-center gap-2">
                <MadeByTag by={shown.made_by} className="mr-auto text-sm text-fg-muted" />
                <RevisionReviewButton projectId={projectId} artifact={shown} all={bundle?.artifacts ?? []} toast={toast} />
                <HistoryButton entity="artifact" id={shown.artifact_id} title={`${shown.author.name} v${shown.version}`} className="btn-ghost text-sm" />
              </div>}
              {shown && <RefinementHistory key={shown.artifact_id} project={projectId} item={shown} />}
              <EvidenceNotices notices={shown?.evidence_notices} />
              {shown ? <ClaimReport key={shown.artifact_id} projectId={projectId} artifactId={shown.artifact_id}
                content={shown.content || "(원문 없음)"} /> : "(원문 없음)"}
            </div>
          </div>
        )}
      </Card>

      {/* v0.91 모바일: 승인/보완은 과제 화면 하단 엄지 영역 바(ProjectWorkspace)에서, 여기서는 다운로드만 */}
      {mobile ? (
        <div className="grid grid-cols-2 gap-2">
          <a className={`btn-ghost justify-center ${bundle?.pptx ? "" : "pointer-events-none opacity-40"}`} href={bundle?.pptx?.url ?? "#"} download>
            <IconDownload className="h-4 w-4" /> PPTX
          </a>
          <a className={`btn-ghost justify-center ${wbs ? "" : "pointer-events-none opacity-40"}`} href={wbs?.url ?? "#"} download>
            <IconSheet className="h-4 w-4" /> WBS XLSX
          </a>
        </div>
      ) : (
      <div className="studio-bar glass-thin fixed inset-x-0 bottom-0 z-sticky border-t border-line px-5 py-3 md:left-[14rem] md:pr-20 lg:left-[16.5rem]">{/* 메뉴를 덮지 않고, 오른쪽 아래 AI 단추 자리를 비운다 */}
        <div className="flex flex-wrap items-center gap-3">
          <div className="text-sm">
            {gate ? (
              <span className="text-danger">
                {gate.kind === "ppt_approval" ? "기술 검토 완료 · 결과 PPT 생성 팀장 승인 대기" : gate.kind === "escalation" ? "기술 검토 2회 보완 필요 · 팀장 승인 필요" : "입력 대기"}
              </span>
            ) : (
              <span className="text-fg-muted">대기 중인 승인 요청 없음</span>
            )}
          </div>
          {canGate && <>
          <button className="btn-ok" disabled={!canApprove || busy} onClick={approve}>
            <IconApprove className="h-4 w-4" /> 승인 및 Slack 전송
          </button>
          <input className="input w-80" placeholder="수정 요청 피드백 (예: 예산 1500만원으로 줄여줘)" value={feedback}
            onChange={(e) => setFeedback(e.target.value)} disabled={!canApprove} />
          <button className="btn-ghost" disabled={!canApprove || busy || !feedback.trim()} onClick={revise}>
            <IconEdit className="h-4 w-4" /> 수정 요청
          </button>
          </>}
          <div className="ml-auto flex gap-2">
            <a className={`btn-ghost ${bundle?.pptx ? "" : "pointer-events-none opacity-40"}`} href={bundle?.pptx?.url ?? "#"} download>
              <IconDownload className="h-4 w-4" /> PPTX 다운로드
            </a>
            <a className={`btn-ghost ${wbs ? "" : "pointer-events-none opacity-40"}`} href={wbs?.url ?? "#"} download>
              <IconSheet className="h-4 w-4" /> WBS XLSX 다운로드
            </a>
          </div>
        </div>
      </div>
      )}
    </div>
  );
}
