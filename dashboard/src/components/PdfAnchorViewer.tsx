/// <reference types="vite/client" />
import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { getDocument, GlobalWorkerOptions, TextLayer } from "pdfjs-dist";
import worker from "pdfjs-dist/build/pdf.worker.min.mjs?url";
import { CloseButton } from "./ui";
import "./PdfAnchorViewer.css";

GlobalWorkerOptions.workerSrc = worker;

type Props = { docId: string; page: number; sha: string; bbox: number[]; onClose: () => void };

export default function PdfAnchorViewer({docId, page, sha, bbox, onClose}: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const surface = useRef<HTMLDivElement>(null);
  const [message, setMessage] = useState("원문을 여는 중입니다.");
  useEffect(() => {
    const modal = dialog.current!;
    const pane = surface.current!;
    modal.showModal();
    let active = true;
    const source = getDocument({url: "/api/docs/" + encodeURIComponent(docId) + "/pdf?sha=" + encodeURIComponent(sha),
      isEvalSupported: false, disableRange: true, disableStream: true});
    void (async () => {
      const doc = await source.promise;
      const pg = await doc.getPage(page);
      if (!active) return;
      const unit = pg.getViewport({ scale: 1 });
      const scale = Math.min(1.75, Math.max(.7, (modal.clientWidth - 40) / unit.width), 4096 / Math.max(unit.width, unit.height));
      // Unrotated, top-left PDF coordinates; use the same rotation as the canvas.
      const view = pg.getViewport({ scale });
      const [x, y, xx, yy] = bbox;
      const [left, top, right, bottom] = view.convertToViewportRectangle([
        pg.view[0] + x / pg.userUnit, pg.view[3] - y / pg.userUnit,
        pg.view[0] + xx / pg.userUnit, pg.view[3] - yy / pg.userUnit,
      ]);
      const canvas = document.createElement("canvas");
      const layer = document.createElement("div");
      const mark = document.createElement("div");
      layer.className = "ax-pdf-text";
      mark.className = "pointer-events-none absolute rounded bg-warn-led/40 ring-2 ring-warn-icon";
      Object.assign(mark.style, {left: Math.min(left, right) + "px", top: Math.min(top, bottom) + "px",
        width: Math.abs(left - right) + "px", height: Math.abs(top - bottom) + "px"});
      const dense = Math.max(1, Math.min(window.devicePixelRatio, 4096 / Math.max(view.width, view.height))); // 화소가 촘촘한 화면에서도 글자가 흐리지 않게
      canvas.width = Math.ceil(view.width * dense);
      canvas.height = Math.ceil(view.height * dense);
      canvas.style.width = pane.style.width = Math.ceil(view.width) + "px";
      pane.style.setProperty("--total-scale-factor", String(scale * pg.userUnit));
      pane.replaceChildren(canvas, layer, mark);
      await pg.render({canvas, viewport: view, transform: [dense, 0, 0, dense, 0, 0]}).promise;
      if (!active) return;
      setMessage("");
      mark.scrollIntoView({block: "center", inline: "center"});
      await new TextLayer({textContentSource: pg.streamTextContent(), container: layer, viewport: view}).render();
    })().catch(() => {if (active) setMessage("원문을 표시할 수 없습니다. 권한과 문서 버전을 확인하세요.");});
    return () => {active = false; modal.close(); pane.replaceChildren(); void source.destroy();};
  }, [docId, page, sha, bbox]);
  // 휴대폰 시트가 열려 있으면 화면의 나머지는 눌리지 않는다(body 가 막는다). 이 창은 그 위에 뜨므로 pointer-events-auto 로 되살린다
  // Esc 는 여기서 직접 닫는다: 시트가 자기 대신 이 창이 닫히도록 Esc 의 기본 동작을 막아 두기 때문에 브라우저가 닫아 주지 않는다
  return createPortal(<dialog aria-label="근거 PDF" ref={dialog} onCancel={onClose} onKeyDown={(e) => { if (e.key === "Escape") { e.preventDefault(); onClose(); } }}
    className="pointer-events-auto m-auto w-[96vw] max-w-5xl rounded-2xl bg-surface text-fg-strong shadow-e3 backdrop:bg-scrim/70">
    <header className="flex items-center justify-between border-b border-line py-2 pl-5 pr-2"><b className="text-t3">근거 원문 <span className="num font-normal text-fg-muted">{page}쪽</span></b><CloseButton onClick={onClose} /></header>
    {message && <p role="status" className="px-5 py-4 text-sm text-fg-muted">{message}</p>}
    <div className="max-h-[78vh] overflow-auto"><div className="relative mx-auto" ref={surface}/></div>
  </dialog>, document.body);
}
