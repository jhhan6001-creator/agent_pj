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
      canvas.width = Math.ceil(view.width);
      canvas.height = Math.ceil(view.height);
      pane.style.width = canvas.width + "px";
      pane.style.setProperty("--total-scale-factor", String(scale * pg.userUnit));
      pane.replaceChildren(canvas, layer, mark);
      await pg.render({canvas, viewport: view}).promise;
      if (!active) return;
      setMessage("");
      mark.scrollIntoView({block: "center", inline: "center"});
      await new TextLayer({textContentSource: pg.streamTextContent(), container: layer, viewport: view}).render();
    })().catch(() => {if (active) setMessage("원문을 표시할 수 없습니다. 권한과 문서 버전을 확인하세요.");});
    return () => {active = false; modal.close(); pane.replaceChildren(); void source.destroy();};
  }, [docId, page, sha, bbox]);
  return createPortal(<dialog aria-label="근거 PDF" ref={dialog} onCancel={onClose}
    className="m-auto w-[96vw] max-w-5xl rounded-2xl bg-surface text-fg-strong shadow-e3 backdrop:bg-scrim/70">
    <header className="flex items-center justify-between border-b border-line py-2 pl-5 pr-2"><b className="text-t3">근거 원문 <span className="num font-normal text-fg-muted">{page}쪽</span></b><CloseButton onClick={onClose} /></header>
    {message && <p role="status" className="px-5 py-4 text-sm text-fg-muted">{message}</p>}
    <div className="max-h-[78vh] overflow-auto"><div className="relative mx-auto" ref={surface}/></div>
  </dialog>, document.body);
}
