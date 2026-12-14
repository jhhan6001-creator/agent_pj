// Platform 1.8.0 · AI 공급자 표시
// 회사 로고는 각 사 상표 사용 지침을 따라야 하므로 쓰지 않는다. 대신 글자 한 자를 넣은 중립 표식을 쓴다.
// 색은 비용 차트(CostPanel)의 공급자 색과 같다: OpenAI #00a888 · Claude #338ced · Gemini #e76624.
// 표식만으로 구분하지 않도록 항상 이름 글자와 함께 쓴다(가독성 R6).

export type ProviderKey = "codex" | "openai" | "gpt" | "claude" | "anthropic" | "gemini" | "google" | "antigravity" | "agy" | string;

const MARKS: Record<string, { letter: string; color: string; label: string; small?: boolean }> = {
  gpt: { letter: "G", color: "#00a888", label: "GPT" },
  claude: { letter: "C", color: "#338ced", label: "Claude" },
  gemini: { letter: "Ge", color: "#e76624", label: "Gemini", small: true },
  antigravity: { letter: "A", color: "#71717A", label: "Antigravity" },
};

export function providerKey(provider: ProviderKey): keyof typeof MARKS | "" {
  const p = (provider || "").toLowerCase();
  if (p.includes("claude") || p.includes("anthropic")) return "claude";
  if (p.includes("antigravity") || p === "agy") return "antigravity";
  if (p.includes("gemini") || p.includes("google")) return "gemini";
  if (p.includes("openai") || p.includes("codex") || p.includes("gpt") || p.includes("chatgpt")) return "gpt";
  return "";
}

export function providerLabel(provider: ProviderKey): string {
  const key = providerKey(provider);
  return key ? MARKS[key].label : provider;
}

/** 공급자 표식. 글자와 함께 쓰는 장식이면 title 없이(aria-hidden), 단독이면 title 을 준다. */
export function ProviderMark({ provider, size = 18, title, className = "" }: {
  provider: ProviderKey; size?: number; title?: string; className?: string;
}) {
  const key = providerKey(provider);
  if (!key) return null;
  const m = MARKS[key];
  return (
    <svg viewBox="0 0 18 18" width={size} height={size} className={`shrink-0 ${className}`}
      role={title ? "img" : undefined} aria-label={title} aria-hidden={title ? undefined : true}>
      {title && <title>{title}</title>}
      <rect x="0.75" y="0.75" width="16.5" height="16.5" rx="4" fill={m.color} fillOpacity="0.16" stroke={m.color} strokeWidth="1.5" />
      <text x="9" y={m.small ? 12.3 : 12.9} textAnchor="middle" fontSize={m.small ? 8.5 : 11} fontWeight="700" fill={m.color}
        fontFamily="Pretendard Variable, Pretendard, system-ui, sans-serif">{m.letter}</text>
    </svg>
  );
}

/** 여러 공급자 표식(중복 제거). 실행 기록 · 사이드바용 */
export function ProviderMarks({ providers, size = 16 }: { providers: ProviderKey[]; size?: number }) {
  const keys = Array.from(new Set(providers.map(providerKey).filter(Boolean)));
  if (!keys.length) return null;
  return (
    <span className="inline-flex items-center gap-1" role="img" aria-label={keys.map((k) => MARKS[k].label).join(" · ")}>
      {keys.map((k) => <ProviderMark key={k} provider={k} size={size} />)}
    </span>
  );
}
