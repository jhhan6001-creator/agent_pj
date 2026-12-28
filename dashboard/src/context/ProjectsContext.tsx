// 4.29.0: 과제 목록을 화면 어디서든 같은 값으로 쓴다. 썸네일 · 담당 · 마지막 수정을 화면마다 따로 받지 않는다(App 이 받아 온 목록 그대로)
import { createContext, useContext, useMemo, type ReactNode } from "react";
import type { Project } from "../api/client";

interface ProjectsValue {
  projects: Project[];
  /** 목록 다시 받기 */
  reload: () => Promise<void>;
}

const ProjectsContext = createContext<ProjectsValue>({ projects: [], reload: async () => undefined });

export function ProjectsProvider({ projects, reload, children }: ProjectsValue & { children: ReactNode }) {
  const value = useMemo(() => ({ projects, reload }), [projects, reload]);
  return <ProjectsContext.Provider value={value}>{children}</ProjectsContext.Provider>;
}

export const useProjects = () => useContext(ProjectsContext);
export const useProject = (id?: string | null) => useProjects().projects.find((p) => p.project_id === id);
