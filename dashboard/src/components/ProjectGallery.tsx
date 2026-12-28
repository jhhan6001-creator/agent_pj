// 4.29.0 과제를 그림으로 보기 (ADR 049): 모든 과제를 같은 크기의 정사각형 그림으로 나란히 놓는다. 그림은 과제 썸네일이고 어느 화면에서나 같다
import { ImagePlus } from "lucide-react";
import { fmtAgo, type Project } from "../api/client";
import { projectStatus, statusMeta } from "../lib/homeSignals";
import { EngineGlyph } from "./AiSignals";
import { StatusMark } from "./Glyphs";
import { LastEditor } from "./ProjectPeople";
import { ProjectThumb, ThumbButton } from "./ProjectThumb";

export default function ProjectGallery({ projects, onOpen, toast }: {
  projects: Project[]; onOpen: (id: string) => void; toast: (t: string, tone?: "info" | "ok" | "err") => void;
}) {
  return (
    <ul className="grid grid-cols-[repeat(auto-fill,minmax(12.5rem,1fr))] gap-4 p-5" aria-label="정식 과제 그림">
      {projects.map((p) => {
        const st = statusMeta(projectStatus(p));
        return (
          <li key={p.project_id} className="group relative overflow-hidden rounded-xl border border-line bg-surface focus-within:border-line-strong hover:border-line-strong">
            <button type="button" onClick={() => onOpen(p.project_id)} className="flex h-full w-full flex-col text-left">
              <ProjectThumb id={p.project_id} size={112} fill className="border-b border-line" />
              <span className="flex w-full flex-1 flex-col gap-1.5 px-3.5 py-3">
                <span className="line-clamp-2 break-keep text-t3 font-semibold text-fg-strong">{p.project_name}</span>
                <span className="mt-auto flex items-center gap-1.5 text-t5">
                  {p.busy ? <EngineGlyph size={14} /> : <StatusMark shape={st.shape} className={st.mark} />}
                  <span className={`min-w-0 flex-1 truncate ${st.text}`}>{st.label}</span>
                  <LastEditor project={p} />
                  <span className="num shrink-0 text-fg-muted">{fmtAgo(p.last_change?.at ?? p.updated_at)}</span>
                </span>
              </span>
            </button>
            {/* 그림이 없는 과제는 올리는 단추가 늘 보이고, 있는 과제는 마우스를 올리거나 초점이 갔을 때 보인다 */}
            <ThumbButton id={p.project_id} toast={toast}
              className={`absolute right-2.5 top-2.5 grid h-9 w-9 place-items-center rounded-full border border-line-strong bg-surface text-fg-secondary shadow-e1 transition-opacity duration-hover hover:text-fg-strong focus-visible:opacity-100 ${
                p.thumb ? "opacity-0 group-hover:opacity-100" : ""}`}>
              <ImagePlus className="h-4 w-4" aria-hidden />
            </ThumbButton>
          </li>
        );
      })}
    </ul>
  );
}
