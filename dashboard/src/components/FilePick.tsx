// Platform 4.30.0 · 파일 하나 고르기 (ADR 050): 브라우저 기본 파일 칸 대신 쓰는 한 줄. 입력자료의 놓는 칸과 같은 모양이다
//  끌어다 놓거나 단추로 고르고, 고른 뒤에는 이름과 크기가 그 자리에 남는다. 받지 않는 종류는 올리기 전에 그 자리에서 알린다.
import { useId, useRef, useState } from "react";
import { X } from "lucide-react";
import { sizeText } from "../lib/library";
import { IconUpload } from "./icons/AxIcons";

export default function FilePick({ label, accept, file, onPick, hint, disabled }: {
  label: string; /** 받는 확장자(「.dxf,.step」) */ accept: string; file: File | null; onPick: (f: File | null) => void; /** 비었을 때의 한 줄 */ hint: string; disabled?: boolean;
}) {
  const [over, setOver] = useState(false);
  const [bad, setBad] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const id = useId();
  const kinds = accept.split(",").map((k) => k.trim().toLowerCase());
  const take = (f?: File | null) => {
    if (!f) return;
    const ok = kinds.some((k) => f.name.toLowerCase().endsWith(k));
    setBad(ok ? "" : `「${f.name}」은 올릴 수 없는 종류입니다. ${kinds.join(", ")} 파일을 골라 주세요.`);
    if (ok) onPick(f);
  };
  return (
    <div>
      <span className="label" id={id}>{label}</span>
      <div className="file-pick" role="group" aria-labelledby={id} data-over={over || undefined} data-has={!!file || undefined}
        onDragOver={(e) => { if (!disabled && e.dataTransfer.types.includes("Files")) { e.preventDefault(); setOver(true); } }}
        onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setOver(false); }}
        onDrop={(e) => { e.preventDefault(); setOver(false); if (!disabled) take(e.dataTransfer.files?.[0]); }}>
        <p>{over ? "여기에 놓으면 고릅니다" : file ? <><b>{file.name}</b><span className="num">{sizeText(file.size)}</span></> : hint}</p>
        {file && <button type="button" className="btn-quiet is-icon" aria-label="고른 파일 빼기" title="고른 파일 빼기" disabled={disabled} onClick={() => onPick(null)}><X className="h-4 w-4" strokeWidth={1.75} /></button>}
        <button type="button" className="btn-ghost" disabled={disabled} onClick={() => input.current?.click()}><IconUpload className="h-4 w-4" />{file ? "다른 파일" : "파일 고르기"}</button>
        <input ref={input} type="file" accept={accept} className="sr-only" tabIndex={-1} aria-label={label} onChange={(e) => { take(e.target.files?.[0]); e.target.value = ""; }} />
      </div>
      {bad && <p role="alert" className="mt-1 text-sm text-danger">{bad}</p>}
    </div>
  );
}
