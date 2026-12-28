// 보고서 · 요약 · 제안서 본문을 그리는 한 곳 (4.30.0 ADR 050). 표와 목록을 읽고, 숫자와 기호 단위가 두 줄로 갈라지지 않게 묶는다
import ReactMarkdown, { type Options } from "react-markdown";
import type { Element, Root } from "hast";
import remarkGfm from "remark-gfm";
import { tie } from "../lib/text";

/** 코드 안의 글은 그대로 둔다: 복사해 쓰는 값이다 */
const units = () => (root: Root) => {
  const visit = (el: Root | Element) => {
    for (const n of el.children) {
      if (n.type === "text") n.value = tie(n.value);
      else if (n.type === "element" && n.tagName !== "code" && n.tagName !== "pre") visit(n);
    }
  };
  visit(root);
};

export default function Markdown({ rehypePlugins, ...rest }: Options) {
  return <ReactMarkdown remarkPlugins={[remarkGfm]} rehypePlugins={[...(rehypePlugins ?? []), units]} {...rest} />;
}
