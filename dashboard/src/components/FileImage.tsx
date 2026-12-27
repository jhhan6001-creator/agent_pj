// 4.30.0 서버에 있는 그림 파일 한 장 (ADR 050). 파일을 읽지 못하면 브라우저의 깨진 그림 표시 대신 그 자리에 무엇이 안 보이는지 적는다
import { useState, type ImgHTMLAttributes, type ReactNode } from "react";
import { Word } from "./ui";

export default function FileImage({ src, lost = "그림을 불러오지 못했습니다", ...rest }: Omit<ImgHTMLAttributes<HTMLImageElement>, "src" | "onError"> & {
  src: string; /** 못 읽었을 때 그 자리에 둘 것. 글이면 ▲ 주의 한 줄로 그린다 */ lost?: ReactNode;
}) {
  const [bad, setBad] = useState("");
  if (bad !== src) return <img {...rest} src={src} onError={() => setBad(src)} />;
  return typeof lost === "string" ? <span className="img-lost"><Word tone="warn" shape="warn">{lost}</Word></span> : <>{lost}</>;
}
