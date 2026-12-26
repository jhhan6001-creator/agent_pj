// 4.29.0: 과제 목록을 화면 어디서든 같은 값으로 쓴다. 썸네일 · 담당 · 마지막 수정을 화면마다 따로 받지 않는다(App 이 받아 온 목록 그대로)
import { createContext, useContext, useMemo, type ReactNode } from "react";
import type { Project } from "../api/client";

interface ProjectsValue {
  projects: Project[];
  /** 4.30.0: 목록을 한 번이라도 받았는지. 받기 전에는 「과제가 없습니다」라고 말하지 않는다 */
  ready: boolean;
  /** 한 번도 못 받은 이유. 화면 맨 위 줄(App)이 알리고 다시 부른다 */
  lost: string;
  /** 목록 다시 받기 */
  reload: () => Promise<void>;
}

const ProjectsContext = createContext<ProjectsValue>({ projects: [], ready: false, lost: "", reload: async () => undefined });

export function ProjectsProvider({ projects, ready, lost, reload, children }: ProjectsValue & { children: ReactNode }) {
  const value = useMemo(() => ({ projects, ready, lost, reload }), [projects, ready, lost, reload]);
  return <ProjectsContext.Provider value={value}>{children}</ProjectsContext.Provider>;
}

export const useProjects = () => useContext(ProjectsContext);
export const useProject = (id?: string | null) => useProjects().projects.find((p) => p.project_id === id);
