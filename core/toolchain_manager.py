"""Core PR 3: 오픈 라이선스 공학 툴체인 감지 · 포터블 설치 관리자.

원칙
- 설치 대상은 매니페스트(core/toolchain_manifest.json)에 있는 오픈 라이선스 툴만이다. 상용 툴(IAR)은 감지만 한다.
- 다운로드 주소는 매니페스트의 허용 호스트(https)만 받는다. url · sha256 이 고정되지 않으면 설치를 거부한다.
- 받은 파일의 SHA256 이 고정값과 1바이트라도 다르면 파일을 지우고 설치를 중단한다 (TC02).
- 설치 위치는 <data>/tools/<tool_id>/<version>/ 뿐이다. 전역 PATH · 레지스트리를 바꾸지 않고, 압축 해제 시 Zip-slip 을 막는다.
- 툴이 없으면 가짜 성공 없이 status="tool_required" 를 돌려준다 (TC03).
- 보드 플래시 도구는 카탈로그와 실행 경로에서 영구 제외한다.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import threading
import time
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, Callable, Optional
from urllib.parse import urlsplit

MANIFEST_PATH = Path(__file__).with_name("toolchain_manifest.json")
PINS_FILE = "toolchain_pins.json"
POLICY_FILE = "toolchain_policy.json"
INSTALLED_MARK = ".rdax_installed.json"

Downloader = Callable[[str], bytes]


class ToolchainError(RuntimeError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def load_manifest(path: Path | None = None) -> dict:
    return json.loads((path or MANIFEST_PATH).read_text(encoding="utf-8"))


def platform_key() -> str:
    return "win32" if sys.platform == "win32" else "linux"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _default_downloader(url: str) -> bytes:
    import urllib.request

    with urllib.request.urlopen(url, timeout=120) as resp:  # noqa: S310 - 허용 호스트 검사 후에만 호출
        return resp.read()


def _safe_member(name: str) -> PurePosixPath:
    """압축 항목 경로 검사: 절대경로 · 드라이브 · '..' 를 거부한다 (Zip-slip)."""
    norm = name.replace("\\", "/")
    p = PurePosixPath(norm)
    if norm.startswith("/") or (len(norm) > 1 and norm[1] == ":") or any(part == ".." for part in p.parts):
        raise ToolchainError("UNSAFE_ARCHIVE", f"허용되지 않는 압축 항목 경로: {name}")
    return p


def extract_archive(data: bytes, kind: str, dest: Path) -> int:
    """zip · tar.* 를 dest 아래에만 푼다. 링크 · 장치 파일은 받지 않는다. 반환: 파일 수."""
    dest.mkdir(parents=True, exist_ok=True)
    root = dest.resolve()
    count = 0
    if kind == "zip":
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            for info in zf.infolist():
                rel = _safe_member(info.filename)
                target = (root / Path(*rel.parts)).resolve() if rel.parts else root
                if root not in target.parents and target != root:
                    raise ToolchainError("UNSAFE_ARCHIVE", f"압축 해제 경로 이탈: {info.filename}")
                mode = (info.external_attr >> 16) & 0o170000
                if mode == 0o120000:
                    raise ToolchainError("UNSAFE_ARCHIVE", f"심볼릭 링크 항목 거부: {info.filename}")
                if info.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(zf.read(info))
                count += 1
        return count
    mode = {"tar.xz": "r:xz", "tar.gz": "r:gz", "tar.bz2": "r:bz2", "tar": "r:"}.get(kind)
    if not mode:
        raise ToolchainError("UNSUPPORTED_ARCHIVE", f"지원하지 않는 압축 형식: {kind}")
    with tarfile.open(fileobj=io.BytesIO(data), mode=mode) as tf:
        for m in tf.getmembers():
            rel = _safe_member(m.name)
            target = (root / Path(*rel.parts)).resolve() if rel.parts else root
            if root not in target.parents and target != root:
                raise ToolchainError("UNSAFE_ARCHIVE", f"압축 해제 경로 이탈: {m.name}")
            if m.issym() or m.islnk() or m.isdev() or m.isfifo():
                raise ToolchainError("UNSAFE_ARCHIVE", f"링크 · 장치 항목 거부: {m.name}")
            if m.isdir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            src = tf.extractfile(m)
            if src is None:
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(src.read())
            if m.mode & 0o111:
                target.chmod(0o755)
            count += 1
    return count


@dataclass
class ToolStatus:
    tool_id: str
    status: str  # ok | tool_required | detect_only_missing
    license: str
    license_open: bool
    auto_install: bool
    version: str
    source: str = ""  # env | portable | path | default_dir | python
    paths: dict[str, str] | None = None
    detected_version: str = ""
    pinned: bool = False
    install_hint: str = ""

    def as_dict(self) -> dict:
        return {k: v for k, v in self.__dict__.items()}


class ToolchainManager:
    def __init__(self, root: Path, manifest: dict | None = None, downloader: Downloader | None = None,
                 env: dict | None = None, which: Callable[[str], Optional[str]] | None = None):
        self.root = Path(root)
        self.tools_dir = self.root / "tools"
        self.manifest = manifest or load_manifest()
        self.downloader = downloader or _default_downloader
        self.env = env if env is not None else os.environ
        self.which = which or shutil.which
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ 정책 · 고정값
    def policy(self) -> dict:
        p = self.root / POLICY_FILE
        data = {"auto_provision_open_tools": False}
        if p.exists():
            try:
                data.update(json.loads(p.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                pass
        data["auto_provision_open_tools"] = bool(data.get("auto_provision_open_tools"))
        return data

    def set_policy(self, auto_provision_open_tools: bool) -> dict:
        self.root.mkdir(parents=True, exist_ok=True)
        data = {"auto_provision_open_tools": bool(auto_provision_open_tools), "updated_at": time.time()}
        (self.root / POLICY_FILE).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return self.policy()

    def pins(self) -> dict:
        p = self.root / PINS_FILE
        if not p.exists():
            return {}
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def artifact(self, tool_id: str) -> dict:
        spec = self.spec(tool_id)
        art = dict((spec.get("artifacts") or {}).get(platform_key()) or {})
        pin = (self.pins().get(tool_id) or {}).get(platform_key()) or {}
        for k in ("url", "sha256", "archive", "version"):
            if pin.get(k):
                art[k] = pin[k]
        return art

    def pin(self, tool_id: str, url: str, sha256: str, archive: str = "", version: str = "") -> dict:
        """팀장이 공식 배포처에서 확인한 주소 · 해시를 고정한다. 허용 호스트(https)만 받는다."""
        spec = self.spec(tool_id)
        if not spec.get("license_open") or not spec.get("auto_install"):
            raise ToolchainError("NOT_INSTALLABLE", "자동 설치 대상이 아닌 툴입니다.")
        self._check_url(spec, url)
        digest = (sha256 or "").strip().lower()
        if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            raise ToolchainError("BAD_SHA256", "SHA256 은 16진수 64자여야 합니다.")
        kind = archive or (self.spec(tool_id).get("artifacts") or {}).get(platform_key(), {}).get("archive") or "zip"
        if kind not in ("zip", "tar.xz", "tar.gz", "tar.bz2"):
            raise ToolchainError("UNSUPPORTED_ARCHIVE", f"지원하지 않는 압축 형식: {kind}")
        pins = self.pins()
        pins.setdefault(tool_id, {})[platform_key()] = {"url": url, "sha256": digest, "archive": kind,
                                                        "version": version or spec.get("version", "")}
        self.root.mkdir(parents=True, exist_ok=True)
        (self.root / PINS_FILE).write_text(json.dumps(pins, ensure_ascii=False, indent=1), encoding="utf-8")
        return pins[tool_id][platform_key()]

    # ------------------------------------------------------------------ 감지
    def spec(self, tool_id: str) -> dict:
        spec = (self.manifest.get("tools") or {}).get(tool_id)
        if not spec:
            raise ToolchainError("UNKNOWN_TOOL", f"매니페스트에 없는 툴: {tool_id}")
        return spec

    def tool_ids(self) -> list[str]:
        return list((self.manifest.get("tools") or {}).keys())

    def _check_url(self, spec: dict, url: str) -> None:
        parts = urlsplit(url or "")
        host = (parts.hostname or "").lower()
        if parts.scheme != "https" or not host or parts.username or parts.password or parts.port:
            raise ToolchainError("URL_NOT_ALLOWED", "https 공식 배포 주소만 받습니다.")
        if host not in [h.lower() for h in spec.get("allowed_hosts") or []]:
            raise ToolchainError("URL_NOT_ALLOWED", f"매니페스트 허용 호스트가 아닙니다: {host}")

    def _portable_dirs(self, tool_id: str) -> list[Path]:
        base = self.tools_dir / tool_id
        if not base.is_dir():
            return []
        out = []
        for ver in sorted(base.iterdir(), reverse=True):
            if (ver / INSTALLED_MARK).exists():
                out.append(ver)
        return out

    @staticmethod
    def _find_in(base: Path, names: list[str]) -> Optional[Path]:
        for name in names:
            direct = base / name
            if direct.is_file():
                return direct
        for sub in ("bin",):
            for name in names:
                p = base / sub / name
                if p.is_file():
                    return p
        for name in names:
            for p in base.rglob(name):
                if p.is_file() and p.parent.name == "bin":
                    return p
        return None

    def _resolve(self, spec: dict, tool_id: str) -> tuple[str, dict[str, str]]:
        exes: dict[str, list[str]] = spec.get("executables") or {}
        if not exes:
            return "", {}
        any_of = bool(spec.get("any_of"))
        candidates: list[tuple[str, list[Path]]] = []
        env_dir = spec.get("env_dir")
        if env_dir and self.env.get(env_dir):
            candidates.append(("env", [Path(self.env[env_dir])]))
        portable = self._portable_dirs(tool_id)
        if portable:
            candidates.append(("portable", portable))
        for source, bases in candidates:
            for base in bases:
                found = {k: self._find_in(base, names) for k, names in exes.items()}
                hits = {k: str(v) for k, v in found.items() if v}
                if hits and (any_of or len(hits) == len(exes)):
                    return source, hits
        hits = {}
        if tool_id == "cadquery":  # Never use the server's generic Python as the CAD venv.
            return "", {}
        for key, names in exes.items():
            for name in names:
                w = self.which(name)
                if w:
                    hits[key] = w
                    break
        if hits and (any_of or len(hits) == len(exes)):
            return "path", hits
        if sys.platform == "win32":
            for d in spec.get("default_dirs") or []:
                found = {k: self._find_in(Path(d), names) for k, names in exes.items()}
                hits = {k: str(v) for k, v in found.items() if v}
                if hits and (any_of or len(hits) == len(exes)):
                    return "default_dir", hits
        return "", {}

    def _version_of(self, exe: str, args: list[str]) -> str:
        try:
            proc = subprocess.run([exe, *args], capture_output=True, text=True, timeout=15)
        except (OSError, subprocess.TimeoutExpired):
            return ""
        text = (proc.stdout or proc.stderr or "").strip().splitlines()
        return text[0][:160] if text else ""

    def detect(self, tool_id: str, probe_version: bool = False) -> ToolStatus:
        spec = self.spec(tool_id)
        art = self.artifact(tool_id) if spec.get("artifacts") else {}
        st = ToolStatus(tool_id=tool_id, status="tool_required", license=spec.get("license", ""),
                        license_open=bool(spec.get("license_open")), auto_install=bool(spec.get("auto_install")),
                        version=str(spec.get("version", "")), install_hint=spec.get("install_hint", ""),
                        pinned=bool(art.get("url") and art.get("sha256")))
        mods = spec.get("python_modules")
        if mods:
            import importlib.util

            found = [m for m in mods if importlib.util.find_spec(m) is not None]
            if len(found) == len(mods):
                st.status, st.source, st.paths = "ok", "python", {m: m for m in found}
            return st
        source, paths = self._resolve(spec, tool_id)
        if paths:
            st.status, st.source, st.paths = "ok", source, paths
            if probe_version and spec.get("verify_args"):
                first = next(iter(paths.values()))
                st.detected_version = self._version_of(first, list(spec["verify_args"]))
        return st

    def require(self, tool_id: str) -> dict:
        """빌드 · 시뮬레이션 직전 호출. 없으면 가짜 성공 없이 tool_required 를 돌려준다."""
        st = self.detect(tool_id)
        if st.status == "ok":
            return {"status": "ok", "tool_id": tool_id, "paths": st.paths, "source": st.source}
        return {"status": "tool_required", "missing_tool_id": tool_id, "license": st.license,
                "install_hint": st.install_hint, "auto_installable": st.auto_install and st.license_open,
                "pinned": st.pinned}

    def status_all(self, probe_version: bool = False) -> list[dict]:
        return [self.detect(t, probe_version).as_dict() for t in self.tool_ids()]

    # ------------------------------------------------------------------ 설치
    def install(self, tool_id: str, *, approved: bool = False) -> dict:
        """팀장 [설치] 클릭(approved=True) 또는 auto_provision_open_tools 정책이 켜져 있을 때만 설치한다."""
        spec = self.spec(tool_id)
        name = tool_id.lower()
        if any(name == d or name.startswith(d) for d in self.manifest.get("flash_tools_denied") or []):
            raise ToolchainError("FLASH_TOOL_DENIED", "보드 플래시 도구는 설치 대상이 아닙니다.")
        if not spec.get("license_open"):
            raise ToolchainError("COMMERCIAL_TOOL", "상용 툴은 자동 설치하지 않습니다. " + spec.get("install_hint", ""))
        if tool_id == "kicad_cli":
            if not approved:
                raise ToolchainError("APPROVAL_REQUIRED", "관리자의 명시적 승인이 필요합니다.")
            exe = self.which("winget") if sys.platform == "win32" else None
            if not exe:
                raise ToolchainError("WINGET_REQUIRED", "Windows winget이 필요합니다.")
            try:
                subprocess.run([exe, "install", "--id", "KiCad.KiCad", "-e", "--source", "winget",
                                "--disable-interactivity"], timeout=900, check=True, capture_output=True)
            except (OSError, subprocess.SubprocessError) as exc:
                raise ToolchainError("INSTALL_FAILED", "KiCad 설치에 실패했습니다.") from exc
            status = self.detect(tool_id, probe_version=True)
            if status.status != "ok":
                raise ToolchainError("INSTALL_FAILED", "설치 후 kicad-cli 경로를 확인하세요.")
            return status.as_dict()
        if not spec.get("auto_install"):
            raise ToolchainError("NOT_INSTALLABLE", spec.get("install_hint", "자동 설치 대상이 아닙니다."))
        if not (approved or self.policy()["auto_provision_open_tools"]):
            raise ToolchainError("APPROVAL_REQUIRED", "팀장 승인(설치 버튼) 또는 자동 프로비저닝 허용이 필요합니다.")
        art = self.artifact(tool_id)
        url, digest = art.get("url"), (art.get("sha256") or "").lower()
        if not url or not digest:
            raise ToolchainError("NOT_PINNED", "공식 배포 주소와 SHA256 이 고정되지 않아 설치하지 않습니다. "
                                 + spec.get("install_hint", ""))
        self._check_url(spec, url)
        version = str(art.get("version") or spec.get("version") or "unknown")
        dest = self.tools_dir / tool_id / version
        with self._lock:
            data = self.downloader(url)
            got = sha256_bytes(data)
            if got != digest:
                del data
                staging = self.tools_dir / tool_id / f".{version}.partial"
                shutil.rmtree(staging, ignore_errors=True)
                raise ToolchainError("HASH_MISMATCH", f"SHA256 불일치로 설치를 중단했습니다 (기대 {digest[:12]}…, 수신 {got[:12]}…).")
            staging = self.tools_dir / tool_id / f".{version}.partial"
            shutil.rmtree(staging, ignore_errors=True)
            try:
                files = extract_archive(data, art.get("archive") or "zip", staging)
            except Exception:
                shutil.rmtree(staging, ignore_errors=True)
                raise
            shutil.rmtree(dest, ignore_errors=True)
            staging.rename(dest)
            mark = {"tool_id": tool_id, "version": version, "sha256": digest, "url": url, "files": files,
                    "installed_at": time.time()}
            (dest / INSTALLED_MARK).write_text(json.dumps(mark, ensure_ascii=False), encoding="utf-8")
        st = self.detect(tool_id, probe_version=True)
        return {"status": st.status, "tool_id": tool_id, "version": version, "path": str(dest), "files": files,
                "detected_version": st.detected_version}
