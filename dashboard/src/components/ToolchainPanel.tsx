// 코어 PR 3 · 관리자 「공학 툴체인」 (팀장 전용)
//  - 4.28.0: 「서버에 모두 설치」 한 번으로 없는 무료 도구를 서버 PC 에 차례로 설치한다. 팀원 PC 에는 설치하지 않는다.
//  - 오픈 라이선스 툴: 고정된 배포 주소 + SHA256 으로만 설치한다. 해시가 다르면 서버가 파일을 지우고 중단한다.
//  - 상용 툴(IAR 9.2): 감지만 하며 설치 · 라이선스 처리는 하지 않는다.
//  - 보드 기록 엔진(OpenOCD)은 서버에 보관만 하고 보드가 꽂힌 PC 가 받아 쓴다(ADR 066). [점검]은 합성 소스로 .hex 생성까지만 확인한다(실기 미검증).
//  4.30.0 (ADR 050): 도구마다 한 줄. 설치가 도는 줄에서 받는 만큼 막대가 차고, 주소 고정 · 다시 설치는 그 줄을 열어 끝낸다
import { useEffect, useState, type CSSProperties } from "react";
import { ChevronDown, Loader2 } from "lucide-react";
import { IconDownload, IconRefresh, IconTest } from "./icons/AxIcons";
import { api, type ToolchainCheck, type ToolchainJobItem, type ToolchainOverview, type ToolchainTool } from "../api/client";
import ActionButton from "./ActionButton";
import { Ledger } from "./Gauges";
import LoadState from "./LoadState";
import { Fold } from "./motion";
import { knit } from "../lib/text";
import { Card, Word } from "./ui";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;

const TOOL: Record<string, [name: string, use: string]> = {
  cadquery: ["CadQuery", "기구 STEP · STL 만들기"],
  skidl: ["SKiDL", "회로 연결표를 KiCad 회로도로 만들기"],
  iar_arm_92: ["IAR for Arm 9.2", "펌웨어를 가장 먼저 빌드하는 상용 도구"],
  arm_none_eabi_gcc: ["Arm GCC", "IAR이 없을 때 쓰는 펌웨어 빌드"],
  mingw_gcc: ["호스트 GCC", "펌웨어 상태 전이를 PC에서 검증"],
  ngspice: ["ngspice", "회로 시뮬레이션"],
  py_sci_stack: ["Python 과학 계산 스택", "전달함수 · 필터 · 열해석"],
  ppt_renderer: ["PPT 렌더러", "슬라이드 그림 만들기 (PowerPoint · LibreOffice)"],
  kicad_cli: ["KiCad", "회로도 · 넷리스트"],
  openocd: ["OpenOCD", "보드 기록 엔진. 보드가 꽂힌 PC가 받아 씁니다"],
};
/** 어디에서 찾았나(core/toolchain_manager.py ToolState.source) */
const FOUND: Record<string, string> = { env: "지정한 경로", portable: "AX가 설치", path: "PATH", default_dir: "기본 설치 위치", python: "Python 환경" };
const STEP_LABEL: Record<string, string> = {
  download: "받는 중", extract: "압축 푸는 중", install: "설치 프로그램 실행 중", prepare: "준비 중", packages: "구성 요소 받는 중", verify: "실행 확인 중",
};
const nameOf = (id: string) => TOOL[id]?.[0] ?? id;

export default function ToolchainPanel({ toast }: { toast: Toast }) {
  const [data, setData] = useState<ToolchainOverview | null>(null);
  const [busy, setBusy] = useState("");
  const [open, setOpen] = useState("");
  const [check, setCheck] = useState<ToolchainCheck | null>(null);

  const [lost, setLost] = useState("");
  const load = async (probe = false): Promise<boolean> => {
    try { setData(await api.toolchains(probe)); setLost(""); return true; }
    catch (e: any) { if (data) toast(e.message, "err"); else setLost(e.message); return false; }
  };
  useEffect(() => { void load(); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  // 설치는 서버에서 계속된다. 화면을 닫았다 열어도 이어서 보인다
  const running = !!data?.job?.running;
  useEffect(() => {
    if (!running) return;
    const timer = window.setInterval(async () => {
      try {
        const next = await api.toolchains(false);
        setData(next);
        if (next.job && !next.job.running) {
          const failed = next.job.items.filter((i) => i.status === "failed").length;
          toast(failed ? `설치하지 못한 도구가 ${failed}개 있습니다. 목록에서 이유를 확인하세요.` : "서버에 설치를 마쳤습니다.", failed ? "err" : "ok");
        }
      } catch { /* 잠깐 끊겨도 다음 차례에 다시 읽는다 */ }
    }, 2000);
    return () => window.clearInterval(timer);
  }, [running]); // eslint-disable-line react-hooks/exhaustive-deps

  const act = async (key: string, fn: () => Promise<void>): Promise<boolean> => {
    setBusy(key);
    try { await fn(); return true; }
    catch (e: any) { toast(e.message || String(e), "err"); return false; }
    finally { setBusy(""); }
  };
  const run = (key: string, fn: () => Promise<unknown>, ok: string) => act(key, async () => { await fn(); toast(ok, "ok"); await load(true); });
  const start = (key: string, fn: () => Promise<{ started: boolean }>) => act(key, async () => {
    toast((await fn()).started ? "서버에서 설치를 시작했습니다. 이 화면을 닫아도 계속됩니다." : "새로 시작할 설치가 없습니다.", "info");
    await load();
  });

  if (!data) return <Card title="공학 툴체인"><LoadState what="서버에 설치된 도구를" lost={lost} retry={load} rows={6} cols={[10, 6, 5]} /></Card>;
  const auto = data.policy.auto_provision_open_tools;
  const missing = data.tools.filter((t) => t.status !== "ok" && t.installable).length;
  return (
    <div className="space-y-5">
      <Card title={<>공학 툴체인 <span className="sec-n num">{data.tools.filter((t) => t.status === "ok").length} / {data.tools.length}</span></>}
        right={<ActionButton icon={<IconRefresh className="h-4 w-4" />} done="확인됨" disabled={!!busy || running} onAction={() => load(true)}>버전 다시 확인</ActionButton>}>
        <div className="set-row">
          <span>회로 검사 · 펌웨어 빌드 · 기구 모델 생성은 모두 서버 PC에서 실행합니다
            <small>여기서 한 번 설치하면 팀원 PC에는 아무것도 설치할 필요가 없습니다. 무료 도구만 설치하고, 고정한 SHA256과 다르면 멈춥니다. KiCad는 서버 계정에 일반 프로그램으로, 나머지는 RD-AX 폴더 안에만 들어갑니다.</small></span>
          <button className={missing || running ? "btn-primary" : "btn-ghost"} disabled={!!busy || running || !missing} onClick={() => void start("all", api.toolchainInstallAll)}>
            {running || busy === "all" ? <Loader2 className="h-4 w-4 animate-spin motion-reduce:animate-none" aria-hidden /> : <IconDownload className="h-4 w-4" />}
            {running ? "서버에 설치하는 중" : missing ? `서버에 모두 설치 (${missing}개)` : "설치할 도구가 없습니다"}</button>
        </div>
        <div className="set-row">
          <span>서버가 켜질 때 빠진 도구를 자동으로 채우기<small>KiCad는 자동으로 설치하지 않습니다. 서버에서 보드에 직접 기록하지는 않습니다.</small></span>
          <button role="switch" aria-checked={auto} aria-label="서버가 켜질 때 빠진 도구를 자동으로 채우기" disabled={!!busy} className="switch"
            onClick={() => void run("policy", () => api.toolchainPolicy(!auto), auto ? "자동 설치를 껐습니다." : "자동 설치를 켰습니다.")}><span className="switch-thumb" aria-hidden /></button>
        </div>
        <ul className="roster border-t border-line" style={{ "--cols": "minmax(0,1.5fr) minmax(0,1fr) 9.5rem 7.5rem" } as CSSProperties}>
          {data.tools.map((t) => {
            const ok = t.status === "ok", can = t.license_open && t.auto_install;
            const item = ok ? undefined : data.job?.items.find((i) => i.tool_id === t.tool_id && i.status !== "done");
            const label = ok ? (can ? "바꾸기" : "") : can ? "설치" : "설치 방법";
            return (
              <li key={t.tool_id} data-open={open === t.tool_id || undefined}>
                <div className="roster-row">
                  <div><b>{nameOf(t.tool_id)}</b><small>{item?.status === "failed" ? item.message : knit(TOOL[t.tool_id]?.[1] ?? "")}</small></div>
                  <div data-tucked={!ok || undefined}><span className="num">{ok && (t.detected_version || t.version)}</span><small>{t.license}</small></div>
                  <div>{item ? <Progress item={item} /> : ok ? <Word tone="accent" shape="ok">설치됨</Word> : t.optional ? <Word shape="idle">선택</Word> : <Word tone="warn" shape="warn">필요</Word>}{ok && t.source && <small>{FOUND[t.source] ?? t.source}</small>}</div>
                  <div className="text-right">{label && <button className="btn-quiet" aria-expanded={open === t.tool_id} aria-label={`${nameOf(t.tool_id)} ${label}`} onClick={() => setOpen(open === t.tool_id ? "" : t.tool_id)}>{label}<ChevronDown className="roster-turn h-4 w-4" aria-hidden /></button>}</div>
                </div>
                {label && <Fold open={open === t.tool_id} lazy><Install t={t} can={can} locked={!!busy || running} pinOne={(body) => run("pin", () => api.toolchainPin(t.tool_id, body), "배포 주소를 고정했습니다.")}
                  install={() => void start(`install:${t.tool_id}`, () => api.toolchainInstall(t.tool_id))} /></Fold>}
              </li>
            );
          })}
        </ul>
      </Card>
      <Card title="빌드 점검" right={
        <ActionButton icon={<IconTest className="h-4 w-4" />} done="끝남" disabled={!!busy || running} onAction={async () => {
          try { setCheck(await api.toolchainCheck()); return true; } catch (e: any) { toast(e.message || String(e), "err"); return false; }
        }}>점검하기</ActionButton>}>
        <p className="px-5 py-3 text-sm text-fg-muted max-md:px-4">합성 소스로 오픈 ARM GCC 링크와 .hex 만들기까지 확인합니다. 보드에 굽거나 실제 기기를 시험하지는 않습니다.</p>
        {check && <div className="border-t border-line px-5 py-4 max-md:px-4" role="status"><CheckResult check={check} /></div>}
      </Card>
    </div>
  );
}

/** 설치가 도는 줄: 무엇을 하는 중인지 글로, 받은 만큼은 막대로 */
function Progress({ item }: { item: ToolchainJobItem }) {
  if (item.status === "queued") return <Word shape="idle">차례를 기다리는 중</Word>;
  if (item.status === "failed") return <Word tone="danger" shape="stop">실패</Word>;
  const part = item.step === "download" && item.total > 0 ? Math.min(1, item.done / item.total) : null;
  return (
    <>
      <Word tone="run" shape="run">{STEP_LABEL[item.step] ?? "설치 중"}{part !== null && <span className="num"> {Math.floor(part * 100)}%</span>}</Word>
      {part !== null && <span className="scale-bar mt-1.5 block" aria-hidden><i style={{ "--v": part } as CSSProperties} /></span>}
    </>
  );
}

/** 이 도구만 설치하거나 받을 주소를 바꾼다. 주소를 고정해야 설치할 수 있다 */
function Install({ t, can, locked, pinOne, install }: { t: ToolchainTool; can: boolean; locked: boolean; pinOne: (body: { url: string; sha256: string; archive: string; version: string }) => Promise<boolean>; install: () => void }) {
  const [pin, setPin] = useState({ url: "", sha256: "", archive: "", version: "" });
  const field = (k: keyof typeof pin, label: string, hint: string, mono = false) => (
    <label className="block"><span className="label">{label}</span><input className={`input ${mono ? "font-mono" : ""}`} placeholder={hint} value={pin[k]} onChange={(e) => setPin({ ...pin, [k]: e.target.value })} /></label>
  );
  return (
    <div className="roster-more">
      {!t.installable && t.status !== "ok" && t.install_hint && <p className="readable text-sm text-fg-muted">{t.install_hint}</p>}
      {t.pin_editable && <div className="grid gap-3 md:grid-cols-[2fr_2fr_1fr_1fr]">{field("url", "공식 배포 주소", "https://")}{field("sha256", "SHA256", "16진수 64자", true)}{field("archive", "압축 형식", "zip · 7z · tar.xz")}{field("version", "버전", "예: 14.3.rel1")}</div>}
      {can && (
        <div className="roster-end !mt-0"><span>
          {t.pin_editable && <button className={t.pinned ? "btn-ghost" : "btn-primary"} disabled={locked || !pin.url || !pin.sha256} onClick={() => void pinOne(pin)}>{t.pinned ? "주소 바꾸기" : "주소 고정"}</button>}
          <button className={t.pinned && t.status !== "ok" ? "btn-primary" : "btn-ghost"} disabled={locked || !t.pinned} title={t.pinned ? "고정한 주소에서 받아 SHA256을 확인한 뒤 설치합니다" : "주소와 SHA256을 먼저 고정하세요"} onClick={install}>
            <IconDownload className="h-4 w-4" />{t.status === "ok" ? "다시 설치" : "이 도구만 설치"}</button>
        </span></div>
      )}
    </div>
  );
}

function CheckResult({ check }: { check: ToolchainCheck }) {
  if (check.status === "tool_required") return <p className="text-sm text-fg"><Word tone="warn" shape="warn">도구가 필요합니다</Word> {nameOf(check.missing_tool_id ?? "")} {check.install_hint}</p>;
  if (check.status !== "built") return <p className="text-sm text-fg"><Word tone="danger" shape="stop">점검 실패</Word> {check.message ?? ""} <span className="text-fg-muted">({check.code ?? check.status})</span></p>;
  return (
    <>
      <p className="mb-3 text-sm"><Word tone="accent" shape="ok">{check.verification_badge || ".hex를 만들었습니다"}</Word></p>
      <Ledger label="빌드 점검 결과" items={[
        { key: "mcu", name: "MCU", value: check.mcu_part ?? "" }, { key: "flash", name: "Flash", value: `${(check.flash_bytes ?? 0).toLocaleString()} B` }, { key: "ram", name: "RAM", value: `${(check.ram_bytes ?? 0).toLocaleString()} B` },
        { key: "fit", name: "메모리", value: check.memory_fits ? "들어감" : "넘침" }]} />
      <p className="mt-3 break-all text-xs text-fg-muted">HEX SHA256 <code>{check.hex_sha256}</code>{check.note && <span className="block">{check.note}</span>}</p>
    </>
  );
}
