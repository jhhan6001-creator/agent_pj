// 4.29.0 과제 썸네일 (ADR 049): 올린 그림이 있으면 그 그림, 없으면 트랙 기본 그림을 같은 모양의 정사각형 칸에 그린다.
//  · 과제를 그리는 화면은 모두 이 조각만 쓴다 → 한 번 올리면 누구에게나, 어느 화면에서나 같은 그림이다.
//  · 옆에 늘 과제 이름이 있으므로 그림은 장식이다(alt="" · aria-hidden).
import { lazy, Suspense, useState, type ReactNode } from "react";
import { projectLabel, thumbUrl, type Project } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { useProject } from "../context/ProjectsContext";
import { matchBeautyMedPreset } from "../lib/beautyMedAssets";
import { TACTILE_ICON_MIN, trackAssetKey } from "../lib/tactileAssets";
import { ProjectAiMark } from "./AiSignals";
import { TactileIcon } from "./fx/TactileIcon";
import { TrackIcon } from "./Glyphs";
import { IconIdea, IconImage, IconProjects } from "./icons/AxIcons";

const ThumbDialog = lazy(() => import("./ThumbDialog"));

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;

/** 그림을 올리지 않은 과제의 기본 그림. 뷰티·의료기기 도메인 키워드가 맞으면 스튜디오 에셋을 먼저 쓰고, 아니면 3D 트랙 · 선 아이콘을 쓴다 */
function DefaultArt({ project, size, fill = false }: { project?: Project; size: number; fill?: boolean }) {
  const [presetLost, setPresetLost] = useState(false);
  const preset = !presetLost && (fill || size >= 28) ? matchBeautyMedPreset(project) : null;
  if (preset) {
    return <img src={preset.url} alt="" loading="lazy" decoding="async" draggable={false} className="h-full w-full object-cover" onError={() => setPresetLost(true)} />;
  }
  const icon = Math.round(size * 0.55);
  if (project?.lifecycle_stage === "IDEA") return <IconIdea size={icon} strokeWidth={1.5} />;
  const track = trackAssetKey(project?.track_type, project?.track_name);
  if (!track) return <IconProjects size={icon} strokeWidth={1.5} />;
  const art = Math.round(size * 0.84);
  return art >= TACTILE_ICON_MIN ? <TactileIcon track={track} size={art} /> : <TrackIcon type={track} size={icon} className="" />;
}

/** fill: 크기를 정하지 않고 부모 너비를 채우는 정사각형 (그림으로 보기) */
export function ProjectThumb({ id, size = 40, fill = false, className = "" }: { id: string; size?: number; fill?: boolean; className?: string }) {
  const project = useProject(id);
  const [broken, setBroken] = useState("");
  const sha = project?.thumb?.sha ?? "";
  const shape = fill ? "aspect-square w-full" : `border border-line ${size >= 56 ? "rounded-xl" : size >= 32 ? "rounded-lg" : "rounded-md"}`;
  return (
    <span aria-hidden="true" style={fill ? undefined : { width: size, height: size }} data-tilt={!fill && size >= 40 ? "" : undefined}
      className={`inline-flex shrink-0 items-center justify-center overflow-hidden bg-surface-subtle text-fg-muted ${shape} ${className}`}>
      {sha && broken !== sha
        ? <img src={thumbUrl(id, sha, fill || size > 80 ? "l" : "s")} alt="" loading="lazy" decoding="async"
            draggable={false} className="h-full w-full object-cover" onError={() => setBroken(sha)} />
        : <DefaultArt project={project} size={size} fill={fill} />}
    </span>
  );
}

/** 썸네일 + 과제 이름 한 줄 (목록의 보조 줄 · 상세의 과제 칸). 과제에 속하지 않으면 이름만 */
export function ProjectTag({ id, name, size = 20, className = "" }: { id: string; name: string; size?: number; className?: string }) {
  return (
    <span className={`inline-flex min-w-0 max-w-full items-center gap-1.5 ${className}`}>
      {id && <ProjectThumb id={id} size={size} />}<span className="truncate">{name}</span>
    </span>
  );
}

/** 할 일 줄의 과제 표시. 제목이 이미 과제 이름으로 시작하면 그림만 두고 이름을 두 번 적지 않는다 */
export function ProjectTagFor({ id, name, title }: { id: string; name: string; title: string }) {
  if (!title.startsWith(name)) return <ProjectTag id={id} name={name} />;
  return id ? <ProjectThumb id={id} size={20} /> : null;
}

/** 과제 목록(사이드바 · 휴대폰 전환 창): 썸네일 모서리에 지금 상태 표시(정상 · 주의 · 정지 · 대기 · 실행 중)를 얹는다 */
export function ProjectFace({ p, size, hollow = false }: { p: Project; size: number; hollow?: boolean }) {
  return (
    <span className="relative inline-flex shrink-0">
      <ProjectThumb id={p.project_id} size={size} />
      <span className="absolute -bottom-1 -right-1 grid h-4 w-4 place-items-center rounded-full bg-surface shadow-e1"><ProjectAiMark p={p} hollow={hollow} /></span>
    </span>
  );
}

/** 썸네일 창을 여는 단추. 누르면 크게 보고, 바꿀 수 있는 사람은 그 자리에서 바꾼다. children 이 없으면 썸네일 자체가 단추다 */
export function ThumbButton({ id, size = 40, toast, className = "", children }: {
  id: string; size?: number; toast: Toast; className?: string; children?: ReactNode;
}) {
  const { can, me } = useAuth();
  const project = useProject(id);
  const [open, setOpen] = useState(false);
  const mine = me?.account?.email;
  // 서버(core/project_thumbs.py can_edit)와 같은 규칙. 저장할 때 서버가 다시 확인한다
  const canEdit = can("edit_project_plans") || (!!mine && [project?.owner?.email, project?.created_by?.email].includes(mine));
  if (!project || (!canEdit && (children || !project.thumb))) return children ? null : <ProjectThumb id={id} size={size} className={className} />;
  const name = projectLabel(project);
  return (
    <>
      <button type="button" aria-haspopup="dialog" onClick={(e) => { e.stopPropagation(); setOpen(true); }}
        title={canEdit ? "과제 썸네일 바꾸기" : "과제 썸네일 크게 보기"}
        aria-label={`${name} 썸네일 ${canEdit ? (project.thumb ? "보기 · 바꾸기" : "올리기") : "크게 보기"}`}
        className={children ? className : `relative shrink-0 rounded-xl ${className}`}>
        {children ?? <>
          <ProjectThumb id={id} size={size} />
          {canEdit && (
            <span aria-hidden="true" className="absolute -bottom-1.5 -right-1.5 grid h-6 w-6 place-items-center rounded-full border border-line-strong bg-surface text-fg-secondary shadow-e1">
              <IconImage className="h-3.5 w-3.5" />
            </span>
          )}
        </>}
      </button>
      {/* 창 안을 누른 일이 바깥의 과제 행 · 카드(누르면 과제 열기)로 번지지 않게 */}
      {open && (
        <span className="contents" onClick={(e) => e.stopPropagation()}>
          <Suspense fallback={null}><ThumbDialog projectId={id} onClose={() => setOpen(false)} toast={toast} /></Suspense>
        </span>
      )}
    </>
  );
}
