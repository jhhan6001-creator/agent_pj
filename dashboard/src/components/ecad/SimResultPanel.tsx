export type Simulation = {
  id: string; status: string; reason?: string; image?: string;
  measures: { metric: string; value: number | null; unit: string; verdict: string; requirement?: string }[];
};

export function CheckStatus({ value }: { value: string }) {
  switch (value.toLowerCase()) {
    case "pass": return <span className="text-emerald-300">PASS</span>;
    case "fail": return <span className="text-rose-300">FAIL</span>;
    case "skipped": return <span className="text-fg-muted">미실행</span>;
    default: return <span className="text-amber-300">판정 불가</span>;
  }
}

export function SimResultPanel({ cases, url }: { cases: Simulation[]; url: (name: string) => string }) {
  if (!cases.length) return null;
  return <section className="rounded-xl border border-line p-4">
    <h3 className="mb-2 font-semibold">시뮬레이션 · 실측 전</h3>
    {cases.map(c => <div key={c.id} className="mt-3 border-t border-line pt-3">
      <p className="mb-2">{c.id} · <CheckStatus value={c.status} /> {c.reason}</p>
      {c.measures.map(m => <div key={m.metric} className="flex flex-wrap gap-4 py-1 tabular-nums">
        <span>{m.metric} {m.requirement}</span>
        <span>{m.value ?? "—"} {m.unit}</span><CheckStatus value={m.verdict} />
      </div>)}
      {c.image && <figure className="mt-3">
        <img loading="lazy" className="w-full max-w-3xl rounded-lg" alt={c.id + " 시뮬레이션 파형"} src={url(c.image)} />
        <figcaption className="mt-2"><a className="text-sky-300" href={url("sim_" + c.id + ".csv")}>파형 CSV 받기</a></figcaption>
      </figure>}
    </div>)}
  </section>;
}
