import type { SVGProps } from "react";

export type ProviderKey = "gpt" | "codex" | "openai" | "claude" | "anthropic" | string;

export function ProviderIcon({ provider, size = 18, title, ...props }: SVGProps<SVGSVGElement> & {
  provider: ProviderKey; size?: number; title?: string;
}) {
  const isClaude = provider === "claude" || provider === "anthropic";
  if (provider !== "gpt" && provider !== "codex" && provider !== "openai" && !isClaude) return null;
  return isClaude ? (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="currentColor" aria-hidden={title ? undefined : true}
      aria-label={title} role={title ? "img" : undefined} {...props}>
      <path d="M11.98 1.5c.62 0 1.12.5 1.12 1.12v7.2l4.06-6.1a1.12 1.12 0 0 1 1.86 1.24l-4.1 6.14 7.2-2.34a1.12 1.12 0 1 1 .69 2.13l-7.17 2.33 7.18 2.33a1.12 1.12 0 1 1-.7 2.13l-7.19-2.33 4.1 6.14a1.12 1.12 0 1 1-1.87 1.24l-4.06-6.1v7.2a1.12 1.12 0 1 1-2.24 0v-7.2l-4.06 6.1a1.12 1.12 0 1 1-1.86-1.24l4.1-6.14-7.2 2.34a1.12 1.12 0 1 1-.69-2.13l7.17-2.33-7.18-2.33a1.12 1.12 0 1 1 .7-2.13l7.19 2.33-4.1-6.14A1.12 1.12 0 1 1 8.8 3.72l4.06 6.1v-7.2c0-.62.5-1.12 1.12-1.12Z" />
    </svg>
  ) : (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" aria-hidden={title ? undefined : true}
      aria-label={title} role={title ? "img" : undefined} {...props}>
      <g stroke="currentColor" strokeWidth="1.35" strokeLinecap="round" strokeLinejoin="round">
        <path d="M12 2.3 17.1 5.2v5.8L12 14 6.9 11V5.2L12 2.3Z" />
        <path d="M12 9.9 17.1 7l5.1 2.9v5.9L17.1 18.7 12 15.8V9.9Z" />
        <path d="M12 9.9 6.9 7 1.8 9.9v5.9l5.1 2.9 5.1-2.9V9.9Z" />
        <path d="m6.9 7 5.1 2.9L17.1 7M6.9 18.7l5.1-2.9 5.1 2.9M1.8 9.9l5.1 3 5.1-3m10.2 0-5.1 3-5.1-3" />
      </g>
    </svg>
  );
}

export function ProviderIcons({ providers, size = 16 }: { providers: string[]; size?: number }) {
  const normalized = Array.from(new Set(providers.map((p) => p.toLowerCase())
    .map((p) => p.includes("claude") || p.includes("anthropic") ? "claude"
      : p.includes("openai") || p.includes("codex") || p === "gpt" ? "gpt" : "").filter(Boolean)));
  if (!normalized.length) return null;
  return <span className="inline-flex items-center gap-1" aria-label={normalized.join(" · ")}>
    {normalized.map((p) => <ProviderIcon key={p} provider={p} size={size} />)}
  </span>;
}
