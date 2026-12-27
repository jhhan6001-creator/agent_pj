import { lazy, Suspense, useMemo, useState } from "react";
import type { Components } from "react-markdown";
import type { Element, ElementContent, Root } from "hast";
import { api, type Claim } from "../api/client";
import useLoad from "../hooks/useLoad";
import { LoadFail } from "./LoadState";
import Markdown from "./Markdown";
import { Word, type WordTone } from "./ui";

const PdfAnchorViewer = lazy(() => import("./PdfAnchorViewer"));
// 4.30.0: 수치가 원문과 다르면 빨강(사람이 고쳐야 한다), 원문을 찾지 못했으면 주황, 맞으면 색 없이 쪽수만 남긴다
const labels: Record<string, [text: string, tone: WordTone, shape?: "warn" | "stop"]> = {
  match: ["수치 일치", "muted"], mismatch: ["수치 불일치", "danger", "stop"], quote_not_found: ["원문 확인 필요", "warn", "warn"],
  unit_incompatible: ["단위 불일치", "danger", "stop"], no_source: ["출처 미확인", "warn", "warn"]};

function ClaimBadge({c}: {c: Claim}) {
  const [open, setOpen] = useState(false);
  const p = c.page || c.source_page;
  const link = p ? "근거 " + p + "쪽" : "근거 없음";
  const label = c.status ? labels[c.status] : undefined;
  const bad = c.status === "mismatch" || c.status === "unit_incompatible";
  return <span className="claim">{" "}
    {c.source_doc && c.bbox && c.page && c.sha ?
      <><button type="button" onClick={() => setOpen(true)}>{link}</button>
        {open && <Suspense fallback=" 원문을 여는 중입니다."><PdfAnchorViewer docId={c.source_doc}
          bbox={c.bbox} sha={c.sha} page={c.page} onClose={() => setOpen(false)}/></Suspense>}</> : <span>{link}</span>}
    {label && <Word tone={label[1]} shape={label[2]}>{label[0]}</Word>}
    {bad && <span>보고서 {c.value} {c.unit}, 원문 {c.original} {c.original_unit}</span>}
  </span>;
}

// Annotate plain Markdown text only. Never reinterpret a claim as markup or a URL.
export function claimMarkup(claims: Claim[]) {
  const badges = new WeakMap<Element, Claim>();
  function badge(claim: Claim): Element {
    const node: Element = {type: "element", tagName: "span", properties: {}, children: []};
    badges.set(node, claim);
    return node;
  }
  const components: Components = {
    span({node, ...props}) {
      const c = node && badges.get(node);
      return c ? <ClaimBadge c={c}/> : <span {...props}/>;
    },
  };
  const annotate = () => (root: Root) => {
    const pending = new Set(claims);
    function visit(el: Element) {
      if (["pre", "code", "a", "del"].includes(el.tagName) || !pending.size) return;
      const parts: ElementContent[] = [];
      for (const child of el.children) {
        if (child.type === "element") visit(child);
        if (child.type !== "text") { parts.push(child); continue; }
        const hits: {end: number; claim: Claim}[] = [];
        for (const claim of pending) {
          const text = claim.text.trim();
          const at = text ? child.value.indexOf(text) : -1;
          if (at < 0) continue;
          hits.push({end: at + text.length, claim});
          pending.delete(claim);
        }
        if (!hits.length) { parts.push(child); continue; }
        let offset = 0;
        for (const {end, claim} of hits.sort((a, b) => a.end - b.end)) {
          parts.push({type: "text", value: child.value.slice(offset, end)}, badge(claim));
          offset = end;
        }
        if (offset < child.value.length) parts.push({type: "text", value: child.value.slice(offset)});
      }
      el.children = parts;
    }
    for (const child of root.children) if (child.type === "element") visit(child);
    if (!pending.size) return;
    root.children.push({type: "element", tagName: "hr", properties: {}, children: []},
      {type: "element", tagName: "strong", properties: {}, children: [{type: "text", value: "인용 문장 · 원문 대조"}]});
    for (const claim of pending) {
      root.children.push({type: "element", tagName: "p", properties: {},
        children: [{type: "text", value: claim.text}, badge(claim)]});
    }
  };
  return {components, rehypePlugins: [annotate]};
}

export function ClaimReport({projectId, artifactId, content}: {projectId: string; artifactId: string; content: string}) {
  const {data, lost, load} = useLoad(() => api.claims(projectId, artifactId), [projectId, artifactId]);
  const markup = useMemo(() => claimMarkup(data?.claims ?? []), [data]);
  // 대조 결과를 못 읽으면 어긋난 수치가 없는 보고서처럼 보인다. 본문은 그대로 두고 맨 위에 알린다
  return <>
    {lost && <LoadFail flush word="원문 대조 결과를 불러오지 못했습니다" retry={load}>{lost}</LoadFail>}
    <Markdown {...markup}>{content}</Markdown>
  </>;
}
