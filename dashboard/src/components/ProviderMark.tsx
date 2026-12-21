// Platform 1.8.0 · AI 공급자 표시 / 1.8.1: GPT · Claude 는 사용자가 제공한 공식 로고(벡터)로 바꿨다.
// GPT 로고는 글자색 토큰(fg-strong, 밝은 판에서 검정), Claude 로고는 원본 주황.
// 표식만으로 구분하지 않도록 항상 이름 글자와 함께 쓴다(가독성 R6).
import { CLAUDE_LOGO, GPT_LOGO } from "./providerLogos";

export type ProviderKey = "codex" | "openai" | "gpt" | "claude" | "anthropic" | "gemini" | "google" | "antigravity" | "agy" | string;

const MARKS: Record<string, { letter: string; color: string; label: string; small?: boolean }> = {
  gpt: { letter: "G", color: "var(--chart-3)", label: "GPT" },
  claude: { letter: "C", color: "var(--chart-1)", label: "Claude" },
  gemini: { letter: "Ge", color: "var(--chart-2)", label: "Gemini", small: true },
  antigravity: { letter: "A", color: "rgb(var(--c-fg-subtle))", label: "Antigravity" },
};

export function providerKey(provider: ProviderKey): keyof typeof MARKS | "" {
  const p = (provider || "").toLowerCase();
  if (p.includes("claude") || p.includes("anthropic")) return "claude";
  if (p.includes("antigravity") || p === "agy" || p.startsWith("connect:agy")) return "antigravity";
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
  if (key === "gemini" || key === "antigravity") return <img src="/brand/gemini.svg" width={size} height={size} alt={title || ""} className={`shrink-0 ${className}`} />;
  if (key === "gpt" || key === "claude") {
    const logo = key === "gpt" ? GPT_LOGO : CLAUDE_LOGO;
    return (
      <svg viewBox={logo.viewBox} width={size} height={size} className={`shrink-0 ${className}`}
        role={title ? "img" : undefined} aria-label={title} aria-hidden={title ? undefined : true}>
        {title && <title>{title}</title>}
        {/* design-lint-disable-next-line L03: Claude 로고는 공급자 원래 색(#D97757), GPT 로고는 글자색 토큰 */}
        <g transform={logo.transform} fill={key === "gpt" ? "rgb(var(--c-fg-strong))" : "#D97757"}><path fillRule="evenodd" d={logo.d} /></g>
      </svg>
    );
  }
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
