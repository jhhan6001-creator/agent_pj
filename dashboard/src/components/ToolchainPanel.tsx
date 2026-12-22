// 코어 PR 3 · 관리자 「공학 툴체인」 (팀장 전용)
//  - 오픈 라이선스 툴: 공식 배포 주소 + SHA256 을 고정한 뒤에만 [설치]. 해시가 다르면 서버가 파일을 지우고 중단한다.
//  - 상용 툴(IAR 9.2): 감지만 하며 설치 · 라이선스 처리는 하지 않는다.
//  - 보드 플래시 도구는 설치 대상이 아니다. [점검]은 합성 소스로 .hex 생성까지만 확인한다(실기 미검증).
import { useEffect, useState } from "react";
import { Loader2, Pin } from "lucide-react";
import { IconCircuit, IconDownload, IconRefresh, IconShield } from "./icons/AxIcons";
import { api, type ToolchainCheck, type ToolchainOverview } from "../api/client";
import { Card, Empty } from "./ui";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;

const TOOL_LABEL: Record<string, string> = {
  iar_arm_92: "IAR Embedded Workbench for Arm 9.2 (상용)",
  arm_none_eabi_gcc: "Arm GNU Toolchain (arm-none-eabi)",
  mingw_gcc: "호스트 GCC (BMC · CEGAR 검증용)",
  ngspice: "ngspice (회로 시뮬레이션)",
  py_sci_stack: "Python 과학 계산 스택",
  ppt_renderer: "PPT 렌더러 (LibreOffice · PowerPoint)",
  kicad_cli: "KiCad CLI (넷리스트 · 회로도)",
};

export default function ToolchainPanel({ toast }: { toast: Toast }) {
  const [data, setData] = useState<ToolchainOverview | null>(null);
  const [busy, setBusy] = useState("");
  const [check, setCheck] = useState<ToolchainCheck | null>(null);
  const [pinFor, setPinFor] = useState("");
  const [pin, setPin] = useState({ url: "", sha256: "", archive: "", version: "" });

  const load = (probe = false) => api.toolchains(probe).then(setData).catch((e) => toast(e.message, "err"));
  useEffect(() => { load(); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const run = async (key: string, fn: () => Promise<unknown>, ok: string) => {
    setBusy(key);
    try {
      await fn();
      toast(ok, "ok");
      await load(true);
    } catch (e: any) {
      toast(e.message || String(e), "err");
    } finally {
      setBusy("");
    }
  };

  if (!data) return <Card title="공학 툴체인"><Empty>불러오는 중입니다.</Empty></Card>;
  return (
    <div className="space-y-4">
      <Card title="공학 툴체인" icon={<IconCircuit size={16} />} right={
        <button className="btn-ghost" disabled={!!busy} onClick={() => run("probe", () => load(true), "버전 확인을 마쳤습니다.")}>
          <IconRefresh size={14} /> 버전 확인
        </button>}>
        <p className="mb-3 text-xs text-fg-muted">
          설치는 공식 배포 주소와 SHA256 을 고정한 오픈 라이선스 툴만 가능하며, 전역 PATH · 레지스트리를 바꾸지 않습니다.
          상용 툴은 감지만 하고, 보드 플래시 도구는 설치 대상이 아닙니다.
        </p>
        <label className="mb-3 flex cursor-pointer items-center gap-2 text-xs text-fg-secondary">
          <input type="checkbox" checked={data.policy.auto_provision_open_tools} disabled={!!busy}
            onChange={(e) => run("policy", () => api.toolchainPolicy(e.target.checked), "자동 설치 정책을 저장했습니다.")} />
          고정된 오픈 라이선스 툴이 없으면 빌드 직전 자동 설치 허용
        </label>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead><tr className="text-left text-xs text-fg-muted">
              <th className="py-1 pr-3">툴</th><th className="pr-3">상태</th><th className="pr-3">라이선스</th><th className="pr-3">버전</th><th />
            </tr></thead>
            <tbody>
              {data.tools.map((t) => (
                <tr key={t.tool_id} className="border-t border-line align-top">
                  <td className="py-2 pr-3">
                    <div>{TOOL_LABEL[t.tool_id] ?? t.tool_id}</div>
                    {t.status !== "ok" && t.install_hint && <div className="mt-1 text-xs text-fg-subtle">{t.install_hint}</div>}
                  </td>
                  <td className="pr-3">
                    {t.status === "ok"
                      ? <span className="text-ok">감지됨{t.source ? ` · ${t.source}` : ""}</span>
                      : <span className="text-warn">필요</span>}
                  </td>
                  <td className="pr-3 text-xs">{t.license_open ? "오픈" : "상용"} · {t.license}</td>
                  <td className="pr-3 font-mono text-xs">{t.detected_version || t.version || "-"}</td>
                  <td className="space-x-1 whitespace-nowrap text-right">
                    {t.license_open && t.auto_install && (
                      <>
                        {t.tool_id !== "kicad_cli" && <button className="btn-ghost" disabled={!!busy} onClick={() => { setPinFor(t.tool_id); setPin({ url: "", sha256: "", archive: "", version: "" }); }}>
                          <Pin size={13} /> {t.pinned ? "주소 변경" : "주소 고정"}
                        </button>}
                        <button className="btn-ghost" disabled={!!busy || (!t.pinned && t.tool_id !== "kicad_cli")}
                          title={t.tool_id === "kicad_cli" ? "winget으로 KiCad 설치" : t.pinned ? "고정된 주소에서 받아 SHA256 을 확인한 뒤 설치합니다." : "먼저 공식 주소와 SHA256 을 고정하세요."}
                          onClick={() => run(`install:${t.tool_id}`, () => api.toolchainInstall(t.tool_id), "설치를 마쳤습니다.")}>
                          {busy === `install:${t.tool_id}` ? <Loader2 size={13} className="animate-spin motion-reduce:animate-none" /> : <IconDownload size={13} />} 설치
                        </button>
                      </>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {pinFor && (
          <div className="mt-3 space-y-2 rounded border border-line-strong p-3 text-sm">
            <div className="text-xs text-fg-muted">{TOOL_LABEL[pinFor] ?? pinFor}: 공식 배포처에서 확인한 주소와 SHA256 을 입력하십시오.</div>
            <input className="input w-full" placeholder="https:// (허용된 공식 호스트만)" value={pin.url} onChange={(e) => setPin({ ...pin, url: e.target.value })} />
            <input className="input w-full font-mono" placeholder="SHA256 (16진수 64자)" value={pin.sha256} onChange={(e) => setPin({ ...pin, sha256: e.target.value })} />
            <div className="flex gap-2">
              <input className="input w-40" placeholder="압축 형식 (zip · tar.xz)" value={pin.archive} onChange={(e) => setPin({ ...pin, archive: e.target.value })} />
              <input className="input w-40" placeholder="버전" value={pin.version} onChange={(e) => setPin({ ...pin, version: e.target.value })} />
              <button className="btn-primary ml-auto" disabled={!!busy} onClick={() => run("pin", async () => { await api.toolchainPin(pinFor, pin); setPinFor(""); }, "배포 주소를 고정했습니다.")}>저장</button>
              <button className="btn-ghost" onClick={() => setPinFor("")}>취소</button>
            </div>
          </div>
        )}
      </Card>
      <Card title="빌드 점검" icon={<IconShield size={16} />} right={
        <button className="btn-ghost" disabled={!!busy} onClick={async () => {
          setBusy("check");
          try { setCheck(await api.toolchainCheck()); } catch (e: any) { toast(e.message || String(e), "err"); } finally { setBusy(""); }
        }}>{busy === "check" ? <Loader2 size={14} className="animate-spin motion-reduce:animate-none" /> : <IconCircuit size={14} />} 점검</button>}>
        <p className="text-xs text-fg-muted">합성 점검 소스로 오픈 ARM GCC 링크와 .hex 생성까지 확인합니다. 보드 플래시 · 실기 시험은 하지 않습니다.</p>
        {check && (
          <div className="mt-3 space-y-1 text-sm">
            {check.status === "built" ? (
              <>
                <div className="text-ok">{check.verification_badge}</div>
                <div className="font-mono text-xs text-fg-secondary">
                  {check.mcu_part} · Flash {check.flash_bytes} B · RAM {check.ram_bytes} B · {check.memory_fits ? "메모리 적합" : "메모리 초과"}
                </div>
                <div className="font-mono text-xs text-fg-subtle">HEX SHA256 {check.hex_sha256}</div>
                {check.note && <div className="text-xs text-warn">{check.note}</div>}
              </>
            ) : check.status === "tool_required" ? (
              <div className="text-warn">필요한 툴이 없습니다: {check.missing_tool_id}. {check.install_hint}</div>
            ) : (
              <div className="text-danger">점검 실패 ({check.code ?? check.status}) {check.message ?? ""}</div>
            )}
          </div>
        )}
      </Card>
    </div>
  );
}
