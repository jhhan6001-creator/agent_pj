"""Core PR 3: Codex 전용 FW 구현(fw_implement) 프로토콜 — 함수 단위 슬라이싱 · 엄격 JSON 응답 계약 · 안전 조립.

- C 소스를 브레이스 깊이 기준 최상위 함수 · 구조체 단위로 잘라 (대상 단위 + 계약 헤더 + 요구사항 + base_sha256)만 보낸다.
  SDK · 바이너리 텍스트는 보내지 않는다(Connect 0.10.5 길이 제한 대응).
- 응답 계약: {path, base_sha256, hunks[], requirement_ids[], tests[], assumptions[]} — 키가 빠지거나 더 있으면 거부.
- 조립기는 프로젝트 상대경로 + 허용 확장자(.c .h .s .md)만 받는다. 절대경로 · '..' · 심볼릭 링크는 차단한다.
  응답 잘림 · 해시 불일치는 그 파일만 재요청 대상으로 표시한다.
- FW 구현 제공자는 Codex 로 고정한다. Codex 가 없으면 대기하며 다른 모델로 자동 전환하지 않는다(F03, connect_jobs).
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

FW_IMPLEMENT_PROVIDER = "codex"
ALLOWED_EXT = {".c", ".h", ".s", ".md"}
RESPONSE_KEYS = {"path", "base_sha256", "hunks", "requirement_ids", "tests", "assumptions"}
MAX_UNIT_CHARS = 6000


def text_sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass
class CUnit:
    name: str
    kind: str  # function | struct | other
    start: int  # 문자 오프셋
    end: int
    text: str


def _strip_spans(src: str) -> list[bool]:
    """주석 · 문자열 · 문자 리터럴 위치를 표시한다(브레이스 계산에서 제외)."""
    mask = [False] * len(src)
    i, n = 0, len(src)
    while i < n:
        c = src[i]
        if src.startswith("//", i):
            j = src.find("\n", i)
            j = n if j < 0 else j
            for k in range(i, j):
                mask[k] = True
            i = j
        elif src.startswith("/*", i):
            j = src.find("*/", i + 2)
            j = n if j < 0 else j + 2
            for k in range(i, j):
                mask[k] = True
            i = j
        elif c in "\"'":
            j = i + 1
            while j < n and src[j] != c:
                j += 2 if src[j] == "\\" else 1
            j = min(n, j + 1)
            for k in range(i, j):
                mask[k] = True
            i = j
        else:
            i += 1
    return mask


def slice_c_source(src: str) -> list[CUnit]:
    """최상위 { } 블록 단위로 자른다. 블록 앞 선언부(함수 머리 · struct 이름)를 단위에 포함한다."""
    mask = _strip_spans(src)
    units: list[CUnit] = []
    depth, seg_start, block_start = 0, 0, None
    for i, c in enumerate(src):
        if mask[i]:
            continue
        if c == "{":
            if depth == 0:
                block_start = i
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0 and block_start is not None:
                end = i + 1
                semi = src.find(";", end)
                between = src[end:semi] if semi >= 0 else "x("
                if semi >= 0 and "{" not in between and "(" not in between and between.count("\n") <= 1:
                    end = semi + 1
                head = src[seg_start:block_start]
                head_code = "".join(ch for k, ch in enumerate(head) if not mask[seg_start + k])
                last = head_code.strip().splitlines()[-1] if head_code.strip() else ""
                kind = "struct" if any(w in head_code for w in ("struct", "enum", "union")) and "(" not in last else (
                    "function" if "(" in head_code else "other")
                name = ""
                if kind == "function":
                    pre = head_code[: head_code.rfind("(")].split()
                    name = pre[-1].lstrip("*") if pre else ""
                else:
                    tail = src[i + 1:end].strip(" ;\n\t")
                    name = tail or (head_code.split()[-1] if head_code.split() else "")
                # 머리 앞 전처리 지시문 · 빈 줄은 이전 단위 밖으로 둔다
                lines = head.split("\n")
                idx = len(lines) - 1
                while idx > 0:
                    prev = lines[idx - 1].strip()
                    if not prev or prev.startswith(("#", "/*", "*", "//")) or prev.endswith(("*/", ";", "}")):
                        break
                    idx -= 1
                start = seg_start + sum(len(x) + 1 for x in lines[:idx])
                units.append(CUnit(name=name, kind=kind, start=start, end=end, text=src[start:end]))
                seg_start = end
            elif depth < 0:
                raise ValueError("브레이스 짝이 맞지 않습니다.")
        elif c == ";" and depth == 0:
            seg_start = i + 1
        elif c == "\n" and depth == 0 and src[seg_start:i].lstrip().startswith("#"):
            seg_start = i + 1
    if depth != 0:
        raise ValueError("브레이스 짝이 맞지 않습니다.")
    return units


def build_request(path: str, src: str, unit_name: str, *, contract_header: str, requirement: str,
                  requirement_ids: list[str]) -> dict:
    units = {u.name: u for u in slice_c_source(src)}
    unit = units.get(unit_name)
    if unit is None:
        raise KeyError(f"단위를 찾지 못했습니다: {unit_name}")
    if len(unit.text) > MAX_UNIT_CHARS:
        raise ValueError("단위가 길어 한 번에 보낼 수 없습니다. 함수를 나눈 뒤 다시 요청하세요.")
    return {"task": "fw_implement", "provider": FW_IMPLEMENT_PROVIDER, "path": path, "base_sha256": text_sha256(src),
            "unit": {"name": unit.name, "kind": unit.kind, "text": unit.text},
            "contract_header": contract_header, "requirement": requirement, "requirement_ids": requirement_ids,
            "response_contract": sorted(RESPONSE_KEYS)}


class ResponseRejected(ValueError):
    def __init__(self, code: str, message: str, retry_path: str = ""):
        super().__init__(message)
        self.code = code
        self.retry_path = retry_path


def _check_rel_path(path: str) -> PurePosixPath:
    if not isinstance(path, str) or not path or "\\" in path or "\x00" in path:
        raise ResponseRejected("PATH_INVALID", "경로 형식이 올바르지 않습니다.")
    p = PurePosixPath(path)
    if p.is_absolute() or (len(path) > 1 and path[1] == ":") or any(part in ("..", "") for part in p.parts):
        raise ResponseRejected("PATH_ESCAPE", f"프로젝트 밖 경로는 받지 않습니다: {path}")
    if p.suffix.lower() not in ALLOWED_EXT:
        raise ResponseRejected("EXT_NOT_ALLOWED", f"허용되지 않은 확장자: {p.suffix}")
    return p


def parse_response(raw: str) -> dict:
    """Codex 응답을 엄격 검사한다. JSON 이 잘렸으면 TRUNCATED 로 표시해 그 파일만 다시 요청한다."""
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise ResponseRejected("TRUNCATED", f"응답 JSON 을 읽지 못했습니다(잘림 가능): {exc}") from exc
    if not isinstance(data, dict) or set(data.keys()) != RESPONSE_KEYS:
        raise ResponseRejected("CONTRACT_KEYS", "응답 키가 계약과 다릅니다.", retry_path=str((data or {}).get("path", "")) if isinstance(data, dict) else "")
    _check_rel_path(data["path"])
    if not isinstance(data["hunks"], list) or not all(
            isinstance(h, dict) and set(h.keys()) == {"old", "new"} and isinstance(h["old"], str) and isinstance(h["new"], str)
            for h in data["hunks"]):
        raise ResponseRejected("HUNKS_INVALID", "hunks 는 {old, new} 문자열 쌍 목록이어야 합니다.", data["path"])
    for key in ("requirement_ids", "tests", "assumptions"):
        if not isinstance(data[key], list) or not all(isinstance(x, str) for x in data[key]):
            raise ResponseRejected("CONTRACT_TYPES", f"{key} 는 문자열 목록이어야 합니다.", data["path"])
    return data


def apply_response(project_root: Path, resp: dict) -> dict[str, Any]:
    """검사를 통과한 응답을 프로젝트 파일에 적용한다. base_sha256 이 다르면 적용하지 않는다."""
    root = Path(project_root).resolve()
    rel = _check_rel_path(resp["path"])
    target = root.joinpath(*rel.parts)
    cur = root
    for part in rel.parts:
        cur = cur / part
        if cur.is_symlink():
            raise ResponseRejected("SYMLINK", "심볼릭 링크 경로에는 쓰지 않습니다.", resp["path"])
    if root not in target.resolve().parents:
        raise ResponseRejected("PATH_ESCAPE", "프로젝트 밖 경로입니다.", resp["path"])
    base = target.read_text(encoding="utf-8") if target.exists() else ""
    if text_sha256(base) != resp["base_sha256"]:
        raise ResponseRejected("BASE_MISMATCH", "기준 해시가 달라 적용하지 않았습니다. 이 파일만 다시 요청합니다.", resp["path"])
    text = base
    for h in resp["hunks"]:
        if h["old"]:
            if text.count(h["old"]) != 1:
                raise ResponseRejected("HUNK_AMBIGUOUS", "변경 위치를 하나로 특정하지 못했습니다.", resp["path"])
            text = text.replace(h["old"], h["new"], 1)
        else:
            text = text + h["new"]
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    return {"path": resp["path"], "before_sha256": resp["base_sha256"], "after_sha256": text_sha256(text),
            "hunks": len(resp["hunks"]), "requirement_ids": resp["requirement_ids"]}
