// Platform 4.74.0 · 도면 레이어 역할 (FIT-01, ADR 075): 레이어마다 무엇을 그린 선인지 사람이 정한다
//  추정은 형상과 이름으로 한다. 이름으로만 짐작한 삽입 부품 · 개구 · 금지 구역과, 이름과 형상이 다른 레이어는 사람이 정하기 전까지 「확인 필요」로 둔다.
//  정한 역할은 파일에 붙고 검사 결과를 다시 계산하게 한다. 빈 칸은 「정하지 않음(추정 사용)」이다.
import { useCallback, useEffect, useState } from "react";
import { ChevronDown } from "lucide-react";
import { api, type DesignFile, type DesignRoles } from "../../api/client";
import ActionButton from "../ActionButton";
import { Fold } from "../motion";
import { PersonTag } from "../People";
import { Word } from "../ui";

const BASIS: Record<string, string> = { geometry: "형상으로 추정", name: "이름으로 추정", none: "" };

export default function LayerRoles({ projectId, file, onSaved, onError }: {
  projectId: string; file: DesignFile; onSaved: () => Promise<void>; onError: (m: string) => void;
}) {
  const [data, setData] = useState<DesignRoles | null>(null);
  const [draft, setDraft] = useState<Record<string, string> | null>(null);
  const [open, setOpen] = useState<boolean | null>(null);
  const load = useCallback(async () => {
    try { setData(await api.designRoles(projectId, file.id)); setDraft(null); } catch (e) { onError((e as Error).message); }
  }, [projectId, file.id, onError]);
  useEffect(() => { void load(); }, [load]);
  if (!data || !data.layers.length) return null;
  const cur = draft ?? data.confirmed, ask = data.open?.length ?? 0, shown = open ?? ask > 0;
  const name = `${file.kind === "pcb" ? "PCB" : "하우징"} ${file.revision}`;
  const save = async () => {
    try { setData(await api.setDesignRoles(projectId, file.id, cur)); setDraft(null); await onSaved(); return true; } catch (e) { onError((e as Error).message); return false; }
  };
  return (
    <section className="side-part">
      <button type="button" className="side-h side-open" aria-expanded={shown} onClick={() => setOpen(!shown)}>
        <h3>{name} 레이어 역할</h3><span>{ask ? `${ask}개 확인 필요` : data.set_by ? "사람이 정함" : "추정"}</span><ChevronDown className="roster-turn h-4 w-4" aria-hidden />
      </button>
      <Fold open={shown} lazy>
        <dl className="rule-list role-list">{data.layers.map((l) => (
          <div key={l.layer}>
            <dt><b>{l.layer}</b><small>{l.note || BASIS[l.basis]}</small>{!cur[l.layer] && data.open?.includes(l.layer) && <Word tone="warn" shape="warn">확인 필요</Word>}</dt>
            <dd><select className="input" aria-label={`${l.layer} 역할`} value={cur[l.layer] ?? ""} onChange={(e) => setDraft({ ...cur, [l.layer]: e.target.value })}>
              <option value="">{l.proposed ? `추정: ${data.choices[l.proposed] ?? l.proposed}` : "정하지 않음"}</option>
              {Object.entries(data.choices).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select></dd>
          </div>
        ))}</dl>
        <p className="part-note">삽입 부품 · 개구 · 금지 구역은 정한 레이어만 잽니다. 같은 파일을 쓰는 모든 조합에 적용됩니다.</p>
        <div className="rule-end">{data.set_by && <PersonTag email={data.set_by} />}<ActionButton done="저장됨" disabled={!draft} onAction={save}>역할 저장</ActionButton></div>
      </Fold>
    </section>
  );
}
