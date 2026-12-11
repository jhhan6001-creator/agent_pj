"""개인 파일을 지정해서 읽고, 드롭존과 Slack 팀 파일을 동기화한다."""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import re
import stat
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import httpx
from watchdog.events import FileSystemEventHandler
from watchdog.observers import Observer

PRIVATE = "01_개인작업"
DROP = "02_팀공유_드롭존"
MIRROR = "03_팀자료_미러"
IDEAS = "아이디어방"
DEFAULT_ROOT = Path("C:/Easytem_MyWork") if os.name == "nt" else Path.home() / "Easytem_MyWork"
LOG = logging.getLogger("eztem-worker.bridge")
UNSAFE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def local_name(name: str, limit: int = 120) -> str:
    name = UNSAFE.sub("_", name).strip(" .")[:limit].rstrip(" .")
    if name.split(".", 1)[0].upper() in {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
                                        *(f"LPT{i}" for i in range(1, 10))}:
        name = "_" + name
    return name or "file"


def is_link(path: Path) -> bool:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def local_path(base: Path, relative: str) -> Path:
    relative = relative.replace("\\", "/")
    parts = relative.split("/")
    if any(part in ("", ".", "..") or UNSAFE.search(part) for part in parts):
        raise ValueError("폴더 기준 상대 경로를 지정해 주세요.")
    path = base
    for part in parts:
        path = path / part
        if is_link(path):
            raise ValueError("연결된 파일이나 폴더는 사용할 수 없습니다.")
    if not path.resolve().is_relative_to(base):
        raise ValueError("지정 폴더 밖의 경로입니다.")
    return path


class _DropEvents(FileSystemEventHandler):
    def __init__(self, notify):
        self.notify = notify

    def on_any_event(self, event):
        if event.event_type in {"created", "modified", "moved", "closed"}:
            self.notify()


class FolderBridge:
    def __init__(self, root: Path, server: str, token: str, max_mb: int = 50):
        self.root = root.expanduser().resolve()
        self.private = self.root / PRIVATE
        self.drop = self.root / DROP
        self.mirror = self.root / MIRROR
        self.max_bytes = max_mb * 1024 * 1024
        url = urlsplit(server)
        if url.scheme not in ("ws", "wss") or not url.hostname:
            raise ValueError("워커 주소는 ws:// 또는 wss:// 형식이어야 합니다.")
        self.url = urlunsplit(("https" if url.scheme == "wss" else "http", url.netloc, "/api/worker", "", ""))
        self.headers = {"Authorization": f"Bearer {token}"}
        self.state_path = self.root / ".eztem-bridge.json"
        self.recent_mirror: tuple[str, ...] = ()
        self.refresh = asyncio.Event()
        self.drop_changed = asyncio.Event()

    def setup(self) -> None:
        for folder in (self.private, self.drop, self.mirror, self.drop / IDEAS):
            local_path(self.root, folder.relative_to(self.root).as_posix()).mkdir(parents=True, exist_ok=True)

    def read_private(self, relative: str) -> str:
        path = local_path(self.root, f"{PRIVATE}/{relative}")
        if not path.is_file() or path.stat().st_size > 25 * 1024 * 1024:
            raise ValueError("25MB 이하의 기존 개인 자료 파일을 지정해 주세요.")
        if path.suffix.lower() == ".pdf":
            import pymupdf

            parts = []
            size = 0
            with pymupdf.open(path) as doc:
                for page in doc:
                    text = page.get_text()
                    parts.append(text)
                    size += len(text)
                    if size >= 24000:
                        break
            result = "\n".join(parts)[:24000]
        elif path.suffix.lower() in {".md", ".txt", ".csv"}:
            with path.open(encoding="utf-8-sig", errors="replace") as stream:
                result = stream.read(24000)
        else:
            raise ValueError("개인 자료 형식은 TXT, MD, CSV, PDF를 지원합니다.")
        if not result.strip():
            raise ValueError("선택한 파일에서 읽을 수 있는 텍스트가 없습니다.")
        return result

    def _save(self, state: dict) -> None:
        tmp = self.state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.state_path)

    def _drop_paths(self):
        for directory, folders, files in os.walk(self.drop, followlinks=False):
            base = Path(directory)
            folders[:] = [name for name in folders if not is_link(base / name)]
            for name in files:
                yield base / name

    async def _upload(self, http: httpx.AsyncClient, state: dict) -> None:
        for path in self._drop_paths():
            relative = path.relative_to(self.drop)
            if len(relative.parts) < 2 or path.name.startswith((".", "~")) or path.suffix.lower() in (".tmp", ".part"):
                continue
            try:
                path = local_path(self.root, f"{DROP}/{relative.as_posix()}")
                info = path.stat()
                if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or not 0 < info.st_size <= self.max_bytes:
                    continue
                signature = [info.st_size, info.st_mtime_ns]
                if state["drop"].get(relative.as_posix()) == signature:
                    continue
                with path.open("rb") as source:
                    data = await asyncio.to_thread(source.read, self.max_bytes + 1)
                    opened = os.fstat(source.fileno())
                if (len(data) != info.st_size or opened.st_mtime_ns != info.st_mtime_ns
                        or (opened.st_dev, opened.st_ino) != (info.st_dev, info.st_ino)):
                    continue
                digest = hashlib.sha256(data).hexdigest()
                response = await http.post(f"{self.url}/upload-dropzone", content=data, params={
                    "destination": relative.parts[0], "name": path.name, "sha256": digest,
                }, headers={"Content-Type": "application/octet-stream"})
                response.raise_for_status()
                if response.json().get("pending"):
                    continue
                state["drop"][relative.as_posix()] = signature
                self._save(state)
            except (httpx.HTTPError, OSError, ValueError) as exc:
                LOG.warning("드롭존 동기화 보류 (%s): %s", path.name, type(exc).__name__)

    async def _download(self, http: httpx.AsyncClient, state: dict) -> None:
        local_path(self.root, MIRROR)
        response = await http.get(f"{self.url}/download-mirror")
        response.raise_for_status()
        for item in response.json()["files"]:
            file_id = item["file_id"]
            if int(item["size"]) > self.max_bytes:
                continue
            old = state["mirror"].get(file_id)
            if old and local_path(self.root, old).is_file():
                continue
            folder = local_name(item["folder"])
            name = local_name(item["name"])
            target = local_path(self.root, f"{MIRROR}/{folder}/{name}")
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists():
                target = local_path(self.root, f"{MIRROR}/{folder}/{local_name(file_id)}_{name}")
            temp = target.with_name(f".{target.name}.part")
            try:
                async with http.stream("GET", f"{self.url}/download-mirror", params={"file_id": file_id}) as download:
                    download.raise_for_status()
                    size = 0
                    with temp.open("xb") as out:
                        async for chunk in download.aiter_bytes():
                            size += len(chunk)
                            if size > self.max_bytes or size > int(item["size"]):
                                raise ValueError("미러 파일 크기 제한을 초과했습니다.")
                            out.write(chunk)
                    if size != int(item["size"]):
                        raise ValueError("미러 파일 크기가 일치하지 않습니다.")
                if target.exists():
                    raise FileExistsError(target)
                temp.replace(target)
                target.chmod(stat.S_IREAD | (0o044 if os.name != "nt" else 0))
                state["mirror"][file_id] = target.relative_to(self.root).as_posix()
                self._save(state)
            finally:
                temp.unlink(missing_ok=True)
        self.recent_mirror = tuple(state["mirror"])[-12:]

    async def run(self) -> None:
        self.setup()
        try:
            state = json.loads(self.state_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            state = {}
        state.setdefault("drop", {})
        state.setdefault("mirror", {})
        loop = asyncio.get_running_loop()
        observer = Observer()
        observer.schedule(_DropEvents(lambda: loop.call_soon_threadsafe(self.drop_changed.set)), str(self.drop), recursive=True)
        observer.start()

        async def uploads(http):
            while True:
                self.drop_changed.clear()
                await asyncio.sleep(3)
                if self.drop_changed.is_set():
                    continue
                try:
                    local_path(self.root, DROP)
                    await self._upload(http, state)
                except (OSError, ValueError) as exc:
                    LOG.warning("드롭존 동기화 보류: %s", type(exc).__name__)
                try:
                    await asyncio.wait_for(self.drop_changed.wait(), 60)
                except asyncio.TimeoutError:
                    pass

        async def downloads(http):
            while True:
                self.refresh.clear()
                try:
                    await self._download(http, state)
                except (httpx.HTTPError, OSError, ValueError) as exc:
                    LOG.warning("미러 동기화 보류: %s", type(exc).__name__)
                try:
                    await asyncio.wait_for(self.refresh.wait(), 60)
                except asyncio.TimeoutError:
                    pass

        try:
            async with httpx.AsyncClient(headers=self.headers, timeout=45) as http:
                async with asyncio.TaskGroup() as group:
                    group.create_task(uploads(http))
                    group.create_task(downloads(http))
        finally:
            observer.stop()
            await asyncio.to_thread(observer.join)
