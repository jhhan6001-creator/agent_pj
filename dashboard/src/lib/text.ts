// Platform 4.30.0 · 서버 글을 화면 글로 (ADR 050, 순수 함수). 줄이 바뀌는 자리를 다듬고, Slack 에 맞춰 쓴 글의 표시를 뗀다
/** 가운뎃점은 앞말 끝에 붙는다. 좁은 칸에서 접혀도 새 줄이 점으로 시작하지 않는다 */
export const glue = (t: string) => t.replace(/ · /g, "\u00a0· ");
/** 숫자와 기호 단위는 한 덩어리다. 「41」과 「°C」가 두 줄로 갈라지지 않는다 */
export const tie = (t: string) =>
  t.replace(/(\d) +(?=(?:°C|℃|[µμ]?(?:m|g|s|A|V|W|F|H|Ω)|[mk](?:m|g|s|A|V|W|F|Ω|L|Hz|Pa|Ah|Wh|cd)|[np](?:m|s|A|F|H)|cm|[MG]?Hz|MΩ|MPa|dB|Ah|Wh|J|N|K|L|lx|lm|sr|rpm|%)(?![A-Za-z0-9]))/g, "$1\u00a0");

/** 화면에 찍는 글 한 줄: 위의 둘을 함께 한다 */
export const knit = (t: string) => glue(tie(t));

/** 화면 낭독기가 읽는 단추 이름. 보이는 말로 시작해야 말로도 누를 수 있다(「요구 조건 정리 누르기」). 보이지 않는 뜻은 쉼표로 뒤에 붙인다 */
export const named = (seen: string, ...more: (string | false | null | undefined)[]) => [seen, ...more].filter(Boolean).join(", ");

/** 서버 글에 섞인 그림 글자(이모지)를 뗀다. 상태는 옆의 도형과 말이 알린다 */
const PICTO = /[\p{Extended_Pictographic}\u23F9\u23F8\u23FA][\uFE0F\u200D]*\s?/gu;
export const clean = (t?: string | null) => (t ?? "").replace(PICTO, "").trim();
/** Slack 에 맞춰 쓴 엔진 글: 머리의 [꼬리표]와 굵게(*…*) · 기울임(_…_) 표시까지 뗀다. 「[승인 대기] 제안 내용 …」 → 「제안 내용 …」 */
export const unslack = (t?: string | null) => clean(t)
  .replace(/^\[[^\]\n]{1,24}\]\s*/, "")
  .replace(/(^|[\s(])\*{1,2}([^\s*](?:[^*\n]*[^\s*])?)\*{1,2}/gm, "$1$2")
  .replace(/^_(.+)_$/gm, "$1");
