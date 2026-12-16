// Platform 1.20 / Engine 2.9 · 긴급 · 단기업무 전용 메뉴 페이지 (Slack #긴급업무 양방향 동기화)
import UrgentTaskPanel from "../components/UrgentTaskPanel";
import { PageHeader } from "../components/ui";

export default function UrgentTasksPage({
  tick,
  toast,
  onChanged,
}: {
  tick: number;
  toast: (t: string, tone?: "info" | "ok" | "err") => void;
  onChanged: () => void;
}) {
  return (
    <div className="min-h-app">
      <PageHeader
        bleed
        title="긴급 · 단기업무"
        eyebrow="Slack #긴급업무 실시간 양방향 동기화"
        desc="대표님 긴급지시, 보고회 준비, 단기 협조 요청을 빠르게 분배·취합하고 1페이지 요약으로 정리합니다."
      />
      <div className="page-wrap pt-2">
        <UrgentTaskPanel tick={tick} toast={toast} onChanged={onChanged} />
      </div>
    </div>
  );
}
