// 코어 PR 3 · 관리자 「공학 툴체인」 (팀장 전용)
//  - 오픈 라이선스 툴: 공식 배포 주소 + SHA256 을 고정한 뒤에만 [설치]. 해시가 다르면 서버가 파일을 지우고 중단한다.
//  - 상용 툴(IAR 9.2): 감지만 하며 설치 · 라이선스 처리는 하지 않는다.
//  - 보드 플래시 도구는 설치 대상이 아니다. [점검]은 합성 소스로 .hex 생성까지만 확인한다(실기 미검증).
//  4.30.0 (ADR 050): 없는 도구만 「설치 방법」을 열어 그 자리에서 주소 고정 → 설치 순서로 끝낸다
import { useEffect, useState, type CSSProperties } from "react";
import { ChevronDown, Loader2 } from "lucide-react";
import { IconDownload, IconRefresh, IconTest } from "./icons/AxIcons";
import { api, type ToolchainCheck, type ToolchainOverview, type ToolchainTool } from "../api/client";
import ActionButton from "./ActionButton";
import { Ledger } from "./Gauges";
import { Fold } from "./motion";
import { Card, Empty, Word } from "./ui";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;

const TOOL: Record<string, [name: string, use: string]> = {
  iar_arm_92: ["IAR Embedded Workbench 9.2", "펌웨어를 가장 먼저 빌드하는 상용 도구"],
  arm_none_eabi_gcc: ["Arm GNU Toolchain", "IAR이 없을 때 쓰는 펌웨어 빌드"],
  mingw_gcc: ["호스트 GCC", "펌웨어 상태 전이를 PC에서 검증"],
  ngspice: ["ngspice", "회로 시뮬레이션"],
  py_sci_stack: ["Python 과학 계산", "전달함수 · 필터 · 열해석"],
  ppt_renderer: ["PPT 렌더러", "슬라이드 그림 만들기 (PowerPoint · LibreOffice)"],
  kicad_cli: ["KiCad", "회로도 · 넷리스트"],
  cadquery: ["CadQuery", "기구 STEP · STL 만들기"],
};
/** 어디에서 찾았나(core/toolchain_manager.py ToolState.source) */
const FOUND: Record<string, string> = { env: "지정한 경로", portable: "AX가 설치", path: "PATH", default_dir: "기본 설치 위치", python: "Python 환경" };
const nameOf = (id: string) => TOOL[id]?.[0] ?? id;

export default function ToolchainPanel({ toast }: { toast: Toast }) {
  const [data, setData] = useState<ToolchainOverview | null>(null);
  const [busy, setBusy] = useState("");
  const [open, setOpen] = useState("");
  const [check, setCheck] = useState<ToolchainCheck | null>(null);

  const load = async (probe = false): Promise<boolean> => { try { setData(await api.toolchains(probe)); return true; } catch (e: any) { toast(e.message, "err"); return false; } };
  useEffect(() => { void load(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const run = async (key: string, fn: () => Promise<unknown>, ok: string): Promise<boolean> => {
    setBusy(key);
    try { await fn(); toast(ok, "ok"); await load(true); return true; }
    catch (e: any) { toast(e.message || String(e), "err"); return false; }
    finally { setBusy(""); }
  };

  if (!data) return <Card title="공학 툴체인"><Empty compact>불러오는 중입니다.</Empty></Card>;
  const auto = data.policy.auto_provision_open_tools;
  return (
    <div className="space-y-5">
      <Card title={<>공학 툴체인 <span className="sec-n num">{data.tools.filter((t) => t.status === "ok").length} / {data.tools.length}</span></>}
        right={<ActionButton icon={<IconRefresh className="h-4 w-4" />} done="확인됨" disabled={!!busy} onAction={() => load(true)}>버전 다시 확인</ActionButton>}>
        <div className="set-row">
          <span>빌드하기 직전에 자동으로 설치<small>주소를 고정한 오픈 소스 도구만 설치합니다. 전역 PATH와 레지스트리는 바꾸지 않고, 보드에 굽는 도구는 설치하지 않습니다.</small></span>
          <button role="switch" aria-checked={auto} aria-label="빌드하기 직전에 자동으로 설치" disabled={!!busy} className="switch"
            onClick={() => void run("policy", () => api.toolchainPolicy(!auto), auto ? "자동 설치를 껐습니다." : "자동 설치를 켰습니다.")}><span className="switch-thumb" aria-hidden /></button>
        </div>
        <ul className="roster border-t border-line" style={{ "--cols": "minmax(0,1.5fr) minmax(0,1fr) 7rem 8rem" } as CSSProperties}>
          {data.tools.map((t) => {
            const ok = t.status === "ok", can = t.license_open && t.auto_install;
            const label = ok ? (can && t.tool_id !== "kicad_cli" ? "주소 변경" : "") : "설치 방법";
            return (
              <li key={t.tool_id} data-open={open === t.tool_id || undefined}>
                <div className="roster-row">
                  <div><b>{nameOf(t.tool_id)}</b><small>{TOOL[t.tool_id]?.[1]}</small></div>
                  <div data-tucked={!ok || undefined}><span className="num">{ok && (t.detected_version || t.version)}</span><small>{t.license}</small></div>
                  <div>{ok ? <Word tone="accent" shape="ok">있음</Word> : <Word shape="idle">없음</Word>}{ok && t.source && <small>{FOUND[t.source] ?? t.source}</small>}</div>
                  <div className="text-right">{label && <button className="btn-quiet" aria-expanded={open === t.tool_id} aria-label={`${nameOf(t.tool_id)} ${label}`} onClick={() => setOpen(open === t.tool_id ? "" : t.tool_id)}>{label}<ChevronDown className="roster-turn h-4 w-4" aria-hidden /></button>}</div>
                </div>
                {label && <Fold open={open === t.tool_id} lazy><Install t={t} can={can} busy={busy} run={run} /></Fold>}
              </li>
            );
          })}
        </ul>
      </Card>
      <Card title="빌드 점검" right={
        <ActionButton icon={<IconTest className="h-4 w-4" />} done="끝남" disabled={!!busy} onAction={async () => {
          try { setCheck(await api.toolchainCheck()); return true; } catch (e: any) { toast(e.message || String(e), "err"); return false; }
        }}>점검하기</ActionButton>}>
        <p className="px-5 py-3 text-sm text-fg-muted max-md:px-4">합성 소스로 오픈 ARM GCC 링크와 .hex 만들기까지 확인합니다. 보드에 굽거나 실제 기기를 시험하지는 않습니다.</p>
        {check && <div className="border-t border-line px-5 py-4 max-md:px-4" role="status"><CheckResult check={check} /></div>}
      </Card>
    </div>
  );
}

/** 주소 고정 → 설치. 채운 단추는 지금 할 단계에만 있다 */
function Install({ t, can, busy, run }: { t: ToolchainTool; can: boolean; busy: string; run: (key: string, fn: () => Promise<unknown>, ok: string) => Promise<boolean> }) {
  const [pin, setPin] = useState({ url: "", sha256: "", archive: "", version: "" });
  const kicad = t.tool_id === "kicad_cli", key = `install:${t.tool_id}`;
  const field = (k: keyof typeof pin, label: string, hint: string, mono = false) => (
    <label className="block"><span className="label">{label}</span><input className={`input ${mono ? "font-mono" : ""}`} placeholder={hint} value={pin[k]} onChange={(e) => setPin({ ...pin, [k]: e.target.value })} /></label>
  );
  return (
    <div className="roster-more">
      {t.install_hint && <p className="readable text-sm text-fg-muted">{t.install_hint}</p>}
      {can && !kicad && <div className="grid gap-3 md:grid-cols-[2fr_2fr_1fr_1fr]">{field("url", "공식 배포 주소", "https://")}{field("sha256", "SHA256", "16진수 64자", true)}{field("archive", "압축 형식", "zip · tar.xz")}{field("version", "버전", "예: 14.3.rel1")}</div>}
      {can && (
        <div className="roster-end !mt-0"><span>
          {!kicad && <button className={t.pinned ? "btn-ghost" : "btn-primary"} disabled={!!busy || !pin.url || !pin.sha256}
            onClick={() => void run("pin", () => api.toolchainPin(t.tool_id, pin), "배포 주소를 고정했습니다.")}>{t.pinned ? "주소 바꾸기" : "주소 고정"}</button>}
          {t.status !== "ok" && <button className={t.pinned || kicad ? "btn-primary" : "btn-ghost"} disabled={!!busy || (!t.pinned && !kicad)}
            title={kicad ? "winget으로 KiCad를 설치합니다" : t.pinned ? "고정한 주소에서 받아 SHA256을 확인한 뒤 설치합니다" : "주소와 SHA256을 먼저 고정하세요"}
            onClick={() => void run(key, () => api.toolchainInstall(t.tool_id), `설치했습니다: ${nameOf(t.tool_id)}`)}>
            {busy === key ? <Loader2 className="h-4 w-4 animate-spin motion-reduce:animate-none" aria-hidden /> : <IconDownload className="h-4 w-4" />}{busy === key ? "설치하는 중" : "설치"}</button>}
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
