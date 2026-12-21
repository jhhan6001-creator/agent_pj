// Platform 1.20 / Engine 2.9 · 긴급 · 단기업무 전용 메뉴 페이지 (Slack #긴급업무 양방향 동기화)
// 4.15.0 10.5: 페이지 머리는 UrgentTaskPanel 안에서 하나로 합친다(완료 포함 토글 · 긴급업무 등록이 머리 오른쪽)
import UrgentTaskPanel from "../components/UrgentTaskPanel";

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
      <UrgentTaskPanel tick={tick} toast={toast} onChanged={onChanged} />
    </div>
  );
}
