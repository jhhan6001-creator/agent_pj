"""Core PR 3: 오픈 라이선스 공학 툴체인 감지 · 포터블 설치 관리자.

원칙
- 설치 대상은 매니페스트(core/toolchain_manifest.json)에 있는 오픈 라이선스 툴만이다. 상용 툴(IAR)은 감지만 한다.
- 다운로드 주소는 매니페스트의 허용 호스트(https)만 받는다. url · sha256 이 고정되지 않으면 설치를 거부한다.
- 받은 파일의 SHA256 이 고정값과 1바이트라도 다르면 파일을 지우고 설치를 중단한다 (TC02).
- 설치 위치는 <data>/tools/<tool_id>/<version>/ 뿐이다. 전역 PATH · 레지스트리를 바꾸지 않고, 압축 해제 시 Zip-slip 을 막는다.
  예외는 KiCad 하나다. 공식 설치 파일을 서버 계정 전용(/currentuser)으로 실행하므로 매번 팀장 클릭이 필요하다.
- Python 도구(CadQuery · SKiDL)는 해시를 고정한 잠금 파일(core/toolchain_locks)로 전용 가상환경에 설치한다. 서버 .venv 는 건드리지 않는다.
- 여러 도구 설치는 ToolchainInstaller 가 서버 PC 에서 하나씩 진행한다. 하나가 실패해도 나머지는 계속한다 (ADR 048).
- 툴이 없으면 가짜 성공 없이 status="tool_required" 를 돌려준다 (TC03).
- 서버에서 보드에 쓰는 실행 경로는 없다. 기록 엔진(OpenOCD)은 보드가 꽂힌 PC 에 내주려고 보관만 하고, 다른 플래시 도구는 제외한다 (ADR 066).
"""
from __future__ import annotations

import hashlib
import io
import json
import logging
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
from typing import Any, Callable, Iterable, Optional
from urllib.parse import urlsplit

log = logging.getLogger(__name__)

MANIFEST_PATH = Path(__file__).with_name("toolchain_manifest.json")
PINS_FILE = "toolchain_pins.json"
POLICY_FILE = "toolchain_policy.json"
LOCKS_DIR = Path(__file__).with_name("toolchain_locks")
INSTALLED_MARK = ".rdax_installed.json"

Downloader = Callable[[str], bytes]
Progress = Callable[[str, int, int], None]  # 단계, 받은 바이트, 전체 바이트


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


def _no_progress(step: str, done: int = 0, total: int = 0) -> None:
    return None


def _stream_download(url: str, dest: Path, progress: Progress) -> str:
    """파일로 나눠 받으며 SHA256 을 계산한다(1 GB 설치 파일을 메모리에 올리지 않는다). 반환: 16진수 해시."""
    import urllib.request

    digest = hashlib.sha256()
    with urllib.request.urlopen(url, timeout=120) as resp, dest.open("wb") as out:  # noqa: S310 - 허용 호스트 검사 후에만 호출
        total, done = int(resp.headers.get("Content-Length") or 0), 0
        while chunk := resp.read(1 << 20):
            out.write(chunk)
            digest.update(chunk)
            done += len(chunk)
            progress("download", done, total)
        if total and done != total:
            raise OSError(f"다운로드가 중간에 끊겼습니다 ({done}/{total})")
    return digest.hexdigest()


def _safe_member(name: str) -> PurePosixPath:
    """압축 항목 경로 검사: 절대경로 · 드라이브 · '..' 를 거부한다 (Zip-slip)."""
    norm = name.replace("\\", "/")
    p = PurePosixPath(norm)
    if norm.startswith("/") or (len(norm) > 1 and norm[1] == ":") or any(part == ".." for part in p.parts):
        raise ToolchainError("UNSAFE_ARCHIVE", f"허용되지 않는 압축 항목 경로: {name}")
    return p


def _strip_top(names: Iterable[str]) -> bool:
    """모든 항목이 한 폴더 아래에 있으면 그 폴더를 벗긴다(Windows 경로 260자 한도에 여유를 둔다)."""
    parts = [PurePosixPath(n.replace("\\", "/")).parts for n in names]
    parts = [p for p in parts if p]
    return bool(parts) and len({p[0] for p in parts}) == 1 and any(len(p) > 1 for p in parts)


def extract_archive(data: bytes | Path, kind: str, dest: Path, strip_top: bool = False) -> int:
    """zip · tar.* · 7z 를 dest 아래에만 푼다. 링크 · 장치 파일은 받지 않는다. 반환: 파일 수."""
    dest.mkdir(parents=True, exist_ok=True)
    root = dest.resolve()
    count = 0
    source: Any = data if isinstance(data, Path) else io.BytesIO(data)

    def target_of(name: str, strip: bool) -> Path:
        parts = _safe_member(name).parts[1 if strip else 0:]
        target = (root / Path(*parts)).resolve() if parts else root
        if root not in target.parents and target != root:
            raise ToolchainError("UNSAFE_ARCHIVE", f"압축 해제 경로 이탈: {name}")
        return target

    if kind == "zip":
        with zipfile.ZipFile(source) as zf:
            infos = zf.infolist()
            strip = strip_top and _strip_top(i.filename for i in infos)
            for info in infos:
                target = target_of(info.filename, strip)
                mode = (info.external_attr >> 16) & 0o170000
                if mode == 0o120000:
                    raise ToolchainError("UNSAFE_ARCHIVE", f"심볼릭 링크 항목 거부: {info.filename}")
                if info.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info) as src, target.open("wb") as out:
                    shutil.copyfileobj(src, out, 1 << 20)
                count += 1
        return count
    if kind == "7z":
        import py7zr

        with py7zr.SevenZipFile(source) as sz:
            members = list(sz.files)
            for m in members:
                target_of(m.filename, False)
                if m.is_symlink or m.is_junction or m.is_socket:
                    raise ToolchainError("UNSAFE_ARCHIVE", f"링크 · 장치 항목 거부: {m.filename}")
            strip = strip_top and _strip_top(m.filename for m in members)
            sz.extractall(path=str(root))
        if strip:
            top = next(p for p in root.iterdir() if p.is_dir())
            inner = top.rename(root / ".rdax_top")
            for child in list(inner.iterdir()):
                child.rename(root / child.name)
            inner.rmdir()
        return sum(1 for m in members if not m.is_directory)
    mode = {"tar.xz": "r:xz", "tar.gz": "r:gz", "tar.bz2": "r:bz2", "tar": "r:"}.get(kind)
    if not mode:
        raise ToolchainError("UNSUPPORTED_ARCHIVE", f"지원하지 않는 압축 형식: {kind}")
    with (tarfile.open(source, mode=mode) if isinstance(source, Path) else tarfile.open(fileobj=source, mode=mode)) as tf:
        tar_members = tf.getmembers()
        strip = strip_top and _strip_top(m.name for m in tar_members)
        for m in tar_members:
            target = target_of(m.name, strip)
            if m.issym() or m.islnk() or m.isdev() or m.isfifo():
                raise ToolchainError("UNSAFE_ARCHIVE", f"링크 · 장치 항목 거부: {m.name}")
            if m.isdir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            src = tf.extractfile(m)
            if src is None:
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with src, target.open("wb") as out:
                shutil.copyfileobj(src, out, 1 << 20)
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
    optional: bool = False       # 지금 쓰는 기능이 없는 도구
    installable: bool = False    # 이 서버에서 버튼으로 바로 설치할 수 있음
    pin_editable: bool = False   # 팀장이 배포 주소를 바꿀 수 있음(압축 파일로 받는 도구만)

    def as_dict(self) -> dict:
        return {k: v for k, v in self.__dict__.items()}


class ToolchainManager:
    def __init__(self, root: Path, manifest: dict | None = None, downloader: Downloader | None = None,
                 env: dict | None = None, which: Callable[[str], Optional[str]] | None = None):
        self.root = Path(root)
        self.tools_dir = self.root / "tools"
        self.manifest = manifest or load_manifest()
        self.downloader = downloader  # 시험용. 없으면 파일로 나눠 받는다.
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
        if spec.get("exact"):  # Connect 소스에도 같은 지문이 적혀 있어 주소만 따로 바꿀 수 없다
            return art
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
        if spec.get("exact"):
            raise ToolchainError("NOT_INSTALLABLE", "RD-AX 판올림으로만 바꿀 수 있는 도구입니다.")
        self._check_url(spec, url)
        digest = (sha256 or "").strip().lower()
        if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            raise ToolchainError("BAD_SHA256", "SHA256 은 16진수 64자여야 합니다.")
        kind = archive or (self.spec(tool_id).get("artifacts") or {}).get(platform_key(), {}).get("archive") or "zip"
        if kind not in ("zip", "7z", "tar.xz", "tar.gz", "tar.bz2"):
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

    def name(self, tool_id: str) -> str:
        """사람이 읽는 도구 이름 (변경 이력에 남는 말)."""
        return str(self.spec(tool_id).get("name") or tool_id)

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
        if spec.get("python_env") or spec.get("exact"):  # 서버의 다른 Python · 다른 판을 이 도구로 오인하지 않는다.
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
                base = Path(d.replace("%LOCALAPPDATA%", self.env.get("LOCALAPPDATA") or "C:\\__none__"))
                found = {k: self._find_in(base, names) for k, names in exes.items()}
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
                        pinned=bool(spec.get("python_env") or (art.get("url") and art.get("sha256"))),
                        optional=bool(spec.get("optional")))
        st.installable = st.license_open and st.auto_install and st.pinned
        st.pin_editable = bool(st.license_open and st.auto_install and spec.get("artifacts") and art.get("archive") != "exe"
                               and not spec.get("exact"))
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
    def check_installable(self, tool_id: str, *, approved: bool = False) -> dict:
        """다운로드 전에 거를 수 있는 조건을 모두 본다. 통과하면 매니페스트 항목을 돌려준다."""
        spec = self.spec(tool_id)
        name = tool_id.lower()
        if any(name == d or name.startswith(d) for d in self.manifest.get("flash_tools_denied") or []):
            raise ToolchainError("FLASH_TOOL_DENIED", "보드 플래시 도구는 설치 대상이 아닙니다.")
        if not spec.get("license_open"):
            raise ToolchainError("COMMERCIAL_TOOL", "상용 툴은 자동 설치하지 않습니다. " + spec.get("install_hint", ""))
        if not spec.get("auto_install"):
            raise ToolchainError("NOT_INSTALLABLE", spec.get("install_hint", "자동 설치 대상이 아닙니다."))
        if spec.get("needs_approval") and not approved:
            raise ToolchainError("APPROVAL_REQUIRED", "관리자의 명시적 승인이 필요합니다.")
        if not (approved or self.policy()["auto_provision_open_tools"]):
            raise ToolchainError("APPROVAL_REQUIRED", "팀장 승인(설치 버튼) 또는 자동 프로비저닝 허용이 필요합니다.")
        if not spec.get("python_env"):
            art = self.artifact(tool_id)
            if not art.get("url") or not art.get("sha256"):
                raise ToolchainError("NOT_PINNED", "공식 배포 주소와 SHA256 이 고정되지 않아 설치하지 않습니다. "
                                     + spec.get("install_hint", ""))
            self._check_url(spec, art["url"])
        need = int(spec.get("need_mb") or 0)
        if need:
            self.root.mkdir(parents=True, exist_ok=True)
            free = shutil.disk_usage(self.root).free // (1 << 20)
            if free < need:
                raise ToolchainError("DISK_FULL", f"서버 PC 디스크가 부족합니다 (필요 {need:,} MB, 남음 {free:,} MB). "
                                                  "공간을 비운 뒤 다시 누르세요.")
        return spec

    def install(self, tool_id: str, *, approved: bool = False, progress: Progress | None = None) -> dict:
        """팀장 [설치] 클릭(approved=True) 또는 auto_provision_open_tools 정책이 켜져 있을 때만 설치한다."""
        spec = self.check_installable(tool_id, approved=approved)
        progress = progress or _no_progress
        with self._lock:
            if spec.get("python_env"):
                version, dest, files = self._install_python_env(tool_id, spec, progress)
            else:
                version, dest, files = self._install_artifact(tool_id, spec, progress)
        progress("verify", 0, 0)
        st = self.detect(tool_id, probe_version=True)
        if st.status != "ok":
            raise ToolchainError("INSTALL_FAILED", "설치는 끝났지만 실행 파일을 찾지 못했습니다. 다시 설치하거나 서버 로그를 확인하세요.")
        return {"status": st.status, "tool_id": tool_id, "version": version, "path": dest, "files": files,
                "detected_version": st.detected_version}

    def _install_artifact(self, tool_id: str, spec: dict, progress: Progress) -> tuple[str, str, int]:
        art = self.artifact(tool_id)
        url, digest = art["url"], art["sha256"].lower()
        kind = art.get("archive") or "zip"
        version = str(art.get("version") or spec.get("version") or "unknown")
        base = self.tools_dir / tool_id
        base.mkdir(parents=True, exist_ok=True)
        staging = base / f".{version}.partial"
        shutil.rmtree(staging, ignore_errors=True)
        package = base / f".{version}.download{'.exe' if kind == 'exe' else ''}"
        try:
            progress("download", 0, 0)
            if self.downloader:
                data = self.downloader(url)
                package.write_bytes(data)
                got = sha256_bytes(data)
            else:
                got = _stream_download(url, package, progress)
            if got != digest:
                raise ToolchainError("HASH_MISMATCH", f"SHA256 불일치로 설치를 중단했습니다 (기대 {digest[:12]}…, 수신 {got[:12]}…).")
            if kind == "exe":
                progress("install", 0, 0)
                self._run([str(package), *spec.get("installer_args", [])], timeout=1800)
                return version, "", 0
            progress("extract", 0, 0)
            files = extract_archive(package, kind, staging, strip_top=bool(spec.get("strip_top")))
            dest = base / version
            shutil.rmtree(dest, ignore_errors=True)
            _rename(staging, dest)
            self._mark(dest, tool_id, version, sha256=digest, url=url, files=files)
            return version, str(dest), files
        except OSError as exc:
            log.warning("툴체인 설치 실패 %s", tool_id, exc_info=True)
            raise ToolchainError("INSTALL_FAILED", "파일을 받거나 저장하지 못했습니다. 서버 PC의 인터넷 연결과 "
                                                   "보안 프로그램을 확인한 뒤 다시 누르세요.") from exc
        finally:
            package.unlink(missing_ok=True)
            shutil.rmtree(staging, ignore_errors=True)

    def _install_python_env(self, tool_id: str, spec: dict, progress: Progress) -> tuple[str, str, int]:
        env_spec = spec["python_env"]
        here = f"{sys.version_info[0]}.{sys.version_info[1]}"
        if here not in env_spec["python"]:
            raise ToolchainError("PYTHON_UNSUPPORTED", f"서버 Python {here} 용 배포본이 없습니다. "
                                                       f"Python {' 또는 '.join(env_spec['python'])} 에서 설치할 수 있습니다.")
        version = str(spec.get("version"))
        dest = self.tools_dir / tool_id / version
        shutil.rmtree(dest, ignore_errors=True)
        dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            progress("prepare", 0, 0)
            self._run([sys.executable, "-m", "venv", str(dest)], timeout=300)
            python = next(p for p in (dest / "Scripts" / "python.exe", dest / "bin" / "python") if p.is_file())
            pip = [str(python), "-I", "-m", "pip", "install", "--disable-pip-version-check", "--no-input",
                   "--no-cache-dir", "--require-hashes"]
            progress("packages", 0, 0)
            for lock in env_spec["locks"]:
                self._run([*pip, "--only-binary", ":all:", "-r", str(LOCKS_DIR / lock)], timeout=1800)
            for lock in env_spec.get("source_locks") or []:
                self._run([*pip, "--no-deps", "--no-build-isolation", "-r", str(LOCKS_DIR / lock)], timeout=600)
            progress("verify", 0, 0)
            self._run([str(python), "-I", "-c", f"import {env_spec['verify_import']}"], timeout=300, cwd=dest)
        except BaseException:
            shutil.rmtree(dest, ignore_errors=True)
            raise
        self._mark(dest, tool_id, version, locks=env_spec["locks"] + (env_spec.get("source_locks") or []))
        return version, str(dest), 0

    @staticmethod
    def _run(cmd: list[str], *, timeout: float, cwd: Path | None = None) -> None:
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                                  stdin=subprocess.DEVNULL, timeout=timeout, cwd=cwd,
                                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except subprocess.TimeoutExpired as exc:
            raise ToolchainError("INSTALL_FAILED", f"설치가 {timeout / 60:.0f}분 안에 끝나지 않아 중단했습니다.") from exc
        except OSError as exc:
            log.warning("툴체인 명령 실행 실패 %s", cmd[0], exc_info=True)
            raise ToolchainError("INSTALL_FAILED", "설치 프로그램을 실행하지 못했습니다. 서버 PC의 보안 프로그램을 확인하세요.") from exc
        if proc.returncode:
            tail = ((proc.stderr or "") + (proc.stdout or "")).strip()[-1500:]
            log.warning("툴체인 설치 명령 종료 코드 %s: %s", proc.returncode, tail)
            last = tail.splitlines()[-1][:200] if tail else ""
            raise ToolchainError("INSTALL_FAILED", f"설치 명령이 실패했습니다 (종료 코드 {proc.returncode}). {last}".strip())

    @staticmethod
    def _mark(dest: Path, tool_id: str, version: str, **extra: Any) -> None:
        mark = {"tool_id": tool_id, "version": version, "installed_at": time.time(), **extra}
        (dest / INSTALLED_MARK).write_text(json.dumps(mark, ensure_ascii=False), encoding="utf-8")


def _rename(src: Path, dest: Path) -> None:
    """Windows 백신이 방금 푼 파일을 잠깐 잡고 있을 수 있어 몇 번 다시 시도한다."""
    for attempt in range(6):
        try:
            src.rename(dest)
            return
        except PermissionError:
            if attempt == 5:
                raise
            time.sleep(1 + attempt)


class ToolchainInstaller:
    """설치 작업 하나를 서버 백그라운드에서 돌리고, 화면이 읽을 진행 상태를 메모리에 둔다."""

    def __init__(self, manager: ToolchainManager):
        self.manager = manager
        self._guard = threading.Lock()
        self._job: dict[str, Any] | None = None
        self._thread: threading.Thread | None = None

    def missing(self, *, approved: bool) -> list[str]:
        """없는 도구 중 지금 설치할 수 있는 것. 자동 실행(approved=False)은 클릭이 필요한 도구를 뺀다."""
        out = []
        for tid in self.manager.tool_ids():
            st = self.manager.detect(tid)
            if st.status != "ok" and st.installable and (approved or not self.manager.spec(tid).get("needs_approval")):
                out.append(tid)
        return sorted(out, key=lambda t: int(self.manager.spec(t).get("need_mb") or 0))

    def snapshot(self) -> dict[str, Any] | None:
        with self._guard:
            return json.loads(json.dumps(self._job)) if self._job else None

    def start(self, tool_ids: list[str], *, approved: bool) -> dict[str, Any]:
        """이미 진행 중이면 새로 시작하지 않고 그 작업을 돌려준다(started=False)."""
        with self._guard:
            if self._job and self._job["running"]:
                return {"started": False, "job": json.loads(json.dumps(self._job))}
            if not tool_ids:
                return {"started": False, "job": json.loads(json.dumps(self._job)) if self._job else None}
            self._job = {"running": True, "started_at": time.time(), "finished_at": None,
                         "items": [{"tool_id": t, "status": "queued", "step": "", "done": 0, "total": 0, "message": ""}
                                   for t in tool_ids]}
            job = json.loads(json.dumps(self._job))
            self._thread = threading.Thread(target=self._work, args=(list(tool_ids), approved), daemon=True,
                                            name="rdax-toolchain-install")
            self._thread.start()
        return {"started": True, "job": job}

    def wait(self, timeout: float | None = None) -> None:
        if self._thread:
            self._thread.join(timeout)

    def _set(self, index: int, **values: Any) -> None:
        with self._guard:
            self._job["items"][index].update(values)

    def _work(self, tool_ids: list[str], approved: bool) -> None:
        try:
            for i, tid in enumerate(tool_ids):
                self._set(i, status="running")
                try:
                    res = self.manager.install(tid, approved=approved, progress=lambda step, done, total, i=i: self._set(
                        i, step=step, done=done, total=total))
                    self._set(i, status="done", step="", message=res.get("detected_version") or res.get("version") or "")
                    log.info("툴체인 설치 완료: %s %s", tid, res.get("version"))
                except ToolchainError as exc:
                    self._set(i, status="failed", step="", message=exc.message)
                except Exception:  # noqa: BLE001 - 하나가 실패해도 나머지 도구는 계속 설치한다
                    log.exception("툴체인 설치 오류: %s", tid)
                    self._set(i, status="failed", step="", message="예상하지 못한 오류입니다. 서버 로그를 확인하세요.")
        finally:
            with self._guard:
                self._job.update(running=False, finished_at=time.time())
