// Platform 4.91.0 · 운영 전환 안내 띠 (5.0 단위 14, ADR 095)
//  · 이전 화면으로 보고 있을 때: 5.0 에서 만든 대화 · 초안이 그대로 있다는 것과 여는 길을 한 줄로 알린다(새 대화 보존)
//  · 운영자가 기능을 잠시 멈췄을 때: 멈춘 것과 그대로 되는 것(읽기 · 열기)을 나눠 말한다. 닫으면 이 탭에서는 다시 띄우지 않는다
//  · 사람별 사유 · 시범 명단은 보이지 않는다(서버도 보내지 않는다)
import { useEffect, useState } from "react";
import { rolloutApi, type MyRecovery } from "../api/rollout";
import type { Route } from "../layouts/AppShell";
import { setRollout, useRollout } from "../lib/rollout";
import { useSessionState } from "../lib/viewState";
import { SegChoice } from "./SegTabs";
import { CloseButton } from "./ui";

export default function RolloutNotice({ go, toast }: { go: (r: Route) => void; toast?: (t: string, tone?: "info" | "ok" | "err") => void }) {
  const r = useRollout();
  const [rec, setRec] = useState<MyRecovery | null>(null);
  const [busy, setBusy] = useState(false);
  const pausedKey = r.paused.map((p) => p.key).join(",");
  const [hidden, setHidden] = useSessionState("rdax.rolloutNotice", "");
  useEffect(() => {
    if (!r.classic) { setRec(null); return; }
    let alive = true;
    rolloutApi.recovery().then((x) => { if (alive) setRec(x); }).catch(() => undefined);
    return () => { alive = false; };
  }, [r.classic]);
  const paused = r.paused.filter((p) => p.key !== "new_ui");
  if (!r.classic && (!paused.length || hidden === pausedKey)) return null;

  const switchTo = async (classic: boolean) => {
    setBusy(true);
    try {
      setRollout(await rolloutApi.setClassic(classic));
      toast?.(classic ? "이전 화면으로 바꿨습니다. 자료는 그대로입니다." : "5.0 화면으로 돌아왔습니다.", "ok");
    } catch (e: any) {
      toast?.(e?.message || "화면을 바꾸지 못했습니다.", "err");
    } finally {
      setBusy(false);
    }
  };
  const kept = rec ? [rec.rooms ? `5.0 대화 ${rec.rooms}개` : "", rec.edit_drafts ? `저장 못 한 내 초안 ${rec.edit_drafts}건` : ""].filter(Boolean) : [];

  return (
    <div role="status" data-rollout-notice className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-line bg-surface px-7 py-2 text-t4 text-fg max-md:items-start max-md:px-4">
      <p className="min-w-0 flex-1 break-keep">
        {r.classic && <>
          {r.forced ? r.why : "이전 화면으로 보고 있습니다."} 과제 · 작업은 이 화면에서 그대로 열립니다.
          {kept.length > 0 && <> {kept.join(" · ")}은(는) 지우지 않고 보존되어 있습니다.</>}
        </>}
        {paused.length > 0 && <>
          {r.classic && " "}
          <b className="font-semibold">잠시 멈춘 기능</b>{" "}
          {paused.map((p, i) => <span key={p.key} title={`멈춘 것: ${p.stops}\n그대로 되는 것: ${p.keeps}`}>{i ? " · " : ""}{p.label}{p.pilot_only ? "(시범 명단만)" : ""}</span>)}.
          {" "}읽기와 열기는 그대로 됩니다. 멈춘 동안 보낸 내용은 저장하지 않고 화면에 돌려드립니다.
        </>}
      </p>
      {r.classic && !!rec?.rooms && <button type="button" className="btn-quiet" onClick={() => go({ page: "rooms" })}>5.0 대화 열기</button>}
      {r.classic && !r.forced && <button type="button" className="btn-ghost" disabled={busy} onClick={() => void switchTo(false)}>5.0 화면으로</button>}
      {!r.classic && <CloseButton label="안내 닫기" className="-mr-2 md:order-last" onClick={() => setHidden(pausedKey)} />}
    </div>
  );
}

/** 내 설정 › 화면: 이전 화면 · 5.0 화면 고르기. 운영자가 정한 경우에는 고를 수 없고 이유만 보인다 */
export function UiGenerationSetting({ toast }: { toast?: (t: string, tone?: "info" | "ok" | "err") => void }) {
  const r = useRollout();
  const [busy, setBusy] = useState(false);
  const pick = async (v: "new" | "classic") => {
    setBusy(true);
    try {
      setRollout(await rolloutApi.setClassic(v === "classic"));
      toast?.(v === "classic" ? "이전 화면으로 바꿨습니다. 자료는 그대로입니다." : "5.0 화면으로 바꿨습니다.", "ok");
    } catch (e: any) {
      toast?.(e?.message || "화면을 바꾸지 못했습니다.", "err");
    } finally {
      setBusy(false);
    }
  };
  const off = busy || r.forced;
  return (
    <div className="set-row" data-ui-generation>
      <span>화면 세대<small>{r.forced ? r.why : "이전 화면은 오른쪽 「내 작업」 갈래와 나의 워크스페이스 메뉴 같은 5.0 요소를 숨깁니다. 과제 · 대화 · 작업 자료는 옮기거나 지우지 않습니다."}</small></span>
      <SegChoice label="화면 세대" value={r.classic ? "classic" : "new"} onChange={(v) => void pick(v)}
        items={[{ id: "new", label: "5.0 화면", disabled: off }, { id: "classic", label: "이전 화면", disabled: off }]} />
    </div>
  );
}
