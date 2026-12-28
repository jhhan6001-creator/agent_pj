"""Slack 업로드, RAG 색인과 워커 미러 카탈로그를 연결한다."""
from __future__ import annotations

import asyncio
import logging
import re
import time
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from weakref import WeakValueDictionary

import httpx
from slack_sdk.errors import SlackApiError

from core.blackboard import safe_name, safe_upload_name
from core.change_log import INDEXED, derived
from .slack_spark import escape, team_summary

LOG = logging.getLogger("rdax.slack.bridge")
FILE_ID = re.compile(r"^F[A-Z0-9]+$")
TS = re.compile(r"^\d{10}\.\d{6}$")
PROJECT_CODE = re.compile(r"^([A-Z]{2,5}-\d{2,4}-\d{2,3})(?:_|$)")
INDEXED_TYPES = {".md", ".txt", ".pdf", ".pptx"}
IDEAS = "아이디어방"


class SlackBridge:
    def __init__(self, adapter: Any):
        self.adapter = adapter
        self.engine = adapter.engine
        self.store = self.engine.ax
        self.channel = adapter.settings.slack_main_channel_id
        self.max_bytes = adapter.settings.slack_bridge_max_mb * 1024 * 1024
        self._member_lock = asyncio.Lock()
        self._members: set[str] = set()
        self._members_until = 0.0
        self._locks: WeakValueDictionary = WeakValueDictionary()
        self._finalizing: set[tuple[str, str]] = set()

    async def member(self, user: str) -> bool:
        if not self.channel or not user:
            return False
        async with self._member_lock:
            if time.monotonic() >= self._members_until:
                client = self.adapter.app.client
                members = set()
                cursor = None
                try:
                    while True:
                        response = await client.conversations_members(channel=self.channel, limit=200, cursor=cursor)
                        members.update(response.get("members") or [])
                        cursor = (response.get("response_metadata") or {}).get("next_cursor")
                        if not cursor:
                            break
                except Exception:
                    LOG.warning("Slack 채널 멤버를 확인하지 못했습니다.", exc_info=True)
                    return False
                self._members = members
                self._members_until = time.monotonic() + 30
        return user in self._members

    def folder(self, project_id: str) -> str:
        code = self.store.project_meta(project_id).get("project_code") or f"IDEA-{project_id.split(':')[-1]}"
        return f"{code}_{safe_name(self.engine.bb.get_project(project_id).project_name)}"

    def catalog(self) -> list[dict]:
        hidden = self.engine.ops.private_projects()
        return [
            {"file_id": row["file_id"], "name": row["name"], "size": row["size"], "folder": self.folder(row["project_id"])}
            for row in self.store.bridge_files() if row["main_channel_id"] == self.channel
            and row["project_id"] not in hidden and row["size"] <= self.max_bytes
        ]

    def destination(self, name: str) -> str | None:
        if name == IDEAS:
            return None
        match = PROJECT_CODE.match(name)
        if not match:
            raise ValueError("드롭존 하위 폴더에 등록된 과제 코드 또는 아이디어방을 사용해 주세요.")
        matches = [pid for pid, meta in self.store.all_project_meta().items()
                   if meta["project_code"] == match[1] and meta["main_channel_id"] == self.channel
                   and meta["lifecycle_stage"] == "ACTIVE"]
        if len(matches) != 1 or matches[0] in self.engine.ops.private_projects():
            raise ValueError("팀 채널에 연결된 정식 과제를 찾을 수 없습니다.")
        return matches[0]

    async def index(self, project_id: str, path: Path, name: str = "") -> dict:
        if self.engine.mcp is None:
            return {}
        source = path
        try:
            if path.suffix.lower() not in INDEXED_TYPES:
                name = name or path.name
                source = path.with_name(f"{path.name}.md")
                if path.suffix.lower() in {".png", ".jpg", ".jpeg"}:
                    summary = await self.engine.memory.record_multimodal_file(project_id, path, original_name=name)
                    text = f"# {name}\n\n{summary}" if summary else f"# {name}\n\nSlack 공유 이미지 파일입니다."
                elif path.suffix.lower() in {".csv", ".json", ".log"}:
                    with path.open(encoding="utf-8-sig", errors="replace") as stream:
                        excerpt = stream.read(100000)
                    text = f"# {name}\n\n{excerpt}"
                else:
                    text = f"# {name}\n\nSlack 공유 파일입니다. 본문 분석을 지원하지 않는 파일 형식입니다."
                source.write_text(text, encoding="utf-8")
            with derived(INDEXED):
                return await self.engine.mcp.ingest_document(str(source), "project", project_id)
        except Exception:
            LOG.warning("Slack 팀 자료의 RAG 적재 실패 (%s)", project_id, exc_info=True)
            return {}

    async def notify(self) -> None:
        hub = self.engine.workers
        sockets = [conn for email in hub.online_emails() for conn in hub.connections(email) if conn.bridge_root]
        if sockets:
            # 알림은 카탈로그 갱신 신호만 전달한다. 파일 정보는 인증된 HTTP 요청에서 확인한다.
            await asyncio.gather(*(asyncio.wait_for(conn.send({"type": "file_sync_available"}), 3)
                                   for conn in sockets), return_exceptions=True)

    async def accept_slack_file(self, client: Any, project_id: str, file: dict) -> None:
        file_id = file.get("id", "")
        if not FILE_ID.fullmatch(file_id) or project_id in self.engine.ops.private_projects():
            return
        async with self._locks.setdefault(("file", file_id), asyncio.Lock()):
            if self.store.bridge_file(file_id) or self.store.is_drop_file(file_id):
                return
            try:
                if not file.get("url_private"):
                    file = (await client.files_info(file=file_id))["file"]
                if file.get("is_external") or file.get("size", 0) > self.max_bytes:
                    return
                url = file.get("url_private_download") or file.get("url_private") or ""
                parsed = urlsplit(url)
                if parsed.scheme != "https" or parsed.hostname != "files.slack.com":
                    return
                name = file.get("name") or file_id
                path = self.engine.bb.inputs_dir(project_id) / safe_upload_name(name)
                headers = {"Authorization": f"Bearer {self.adapter.settings.slack_bot_token}"}
                size = 0
                try:
                    async with httpx.AsyncClient(follow_redirects=True, timeout=45) as http:
                        async with http.stream("GET", url, headers=headers) as response:
                            response.raise_for_status()
                            with path.open("xb") as out:
                                async for chunk in response.aiter_bytes():
                                    size += len(chunk)
                                    if size > self.max_bytes:
                                        raise ValueError("Slack 파일 크기 제한을 초과했습니다.")
                                    out.write(chunk)
                    self.store.save_bridge_file(file_id, project_id, path, name, size)
                except Exception:
                    path.unlink(missing_ok=True)
                    raise
                await self.notify()
                await self.index(project_id, path, name)
                try:
                    await self.engine.slack_ingest.ingest_files_and_urls(
                        project_id,
                        file_paths=[path],
                        original_names={path.name: name},
                        file_ids={path.name: file_id},
                        speaker="Slack 공유",
                    )
                except Exception:
                    LOG.debug("Slack 브리지 파일 근거 DB 자동 반영 생략 (%s)", file_id, exc_info=True)
            except (SlackApiError, httpx.HTTPError, ValueError, OSError):
                LOG.warning("Slack 파일 미러 등록 실패 (%s)", file_id, exc_info=True)

    async def file_shared(self, client: Any, event: dict) -> None:
        file_id = event.get("file_id", "")
        if event.get("channel_id") not in (None, "", self.channel) or not FILE_ID.fullmatch(file_id):
            return
        if self.store.bridge_file(file_id) or self.store.is_drop_file(file_id):
            return
        try:
            file = (await client.files_info(file=file_id))["file"]
        except SlackApiError:
            LOG.info("공유 파일을 Slack에서 아직 조회할 수 없습니다 (%s).", file_id)
            return
        shares = file.get("shares") or {}
        for visibility in ("public", "private"):
            for share in (shares.get(visibility) or {}).get(self.channel, []):
                ts = share.get("ts", "")
                known = self.store.slack_message(self.channel, ts)
                thread_ts = share.get("thread_ts") or (known or {}).get("thread_ts") or ts
                if TS.fullmatch(thread_ts):
                    pid = self.adapter.track_thread(self.channel, thread_ts, file.get("name", ""))
                    await self.accept_slack_file(client, pid, file)
                    return

    async def upload(self, *, user: str, email: str, destination: str, digest: str,
                     name: str, content: bytes) -> dict:
        pid = self.destination(destination)
        key = (pid or IDEAS, digest)
        async with self._locks.setdefault(key, asyncio.Lock()):
            receipt = self.store.drop_upload(*key, email)
            client = self.adapter.app.client
            existing = False
            pid = receipt["project_id"] or pid
            if pid is None:
                response = await client.chat_postMessage(channel=self.channel, text=f"📎 {escape(name)} · 새 아이디어",
                                                         unfurl_links=False)
                ts = response["ts"]
                pid = self.adapter.track_thread(self.channel, ts, name)
                self.adapter.observe({"ts": ts, "user": user, "text": name}, pid, client)
                self.store.update_drop_upload(*key, project_id=pid, file_id="")
                await self.adapter.record_activity(client, user, self.channel, "file_upload", name, project_id=pid)
            thread_ts = self.store.project_meta(pid)["thread_ts"]
            file_id = receipt["file_id"]
            suffix = Path(name).suffix[:12].lower()
            path = self.engine.bb.inputs_dir(pid) / f"drop_{digest[:20]}_{safe_name(Path(name).stem)}{suffix}"
            if file_id and not self.store.bridge_file(file_id):
                try:
                    known = (await client.files_info(file=file_id))["file"]
                    existing = any(
                        self.channel in (known.get("shares") or {}).get(visibility, {})
                        for visibility in ("public", "private")
                    )
                except SlackApiError as exc:
                    if exc.response.get("error") not in ("file_not_found", "file_not_found_or_access_denied"):
                        raise
            elif file_id:
                existing = True
            if not existing:
                if not path.exists():
                    staging = path.with_name(f".{uuid.uuid4().hex}.tmp")
                    try:
                        await asyncio.to_thread(staging.write_bytes, content)
                        staging.replace(path)
                    finally:
                        staging.unlink(missing_ok=True)
                response = await client.files_getUploadURLExternal(filename=name, length=len(content))
                file_id = response["file_id"]
                async with httpx.AsyncClient(timeout=40) as http:
                    sent = await http.post(response["upload_url"], content=content, headers={
                        "Content-Type": "application/octet-stream",
                    })
                    sent.raise_for_status()
                self.store.update_drop_upload(*key, project_id=pid, file_id=file_id)
                await client.files_completeUploadExternal(
                    files=[{"id": file_id, "title": name}], channel_id=self.channel, thread_ts=thread_ts,
                )
            mirror = self.store.bridge_file(file_id)
            if mirror is None:
                self.store.save_bridge_file(file_id, pid, path, name, len(content))
                await self.notify()
            else:
                path = Path(mirror["path"])
            finished = bool(receipt["summary_ts"]) and (receipt["indexed"] or self.engine.mcp is None)
            if not finished and key not in self._finalizing:
                self._finalizing.add(key)
                self.engine._spawn(self.finish_upload(key, receipt, pid, file_id, path, name, thread_ts))
            return {"project_id": pid, "file_id": file_id, "pending": not finished}

    async def finish_upload(self, key: tuple[str, str], receipt: dict, pid: str, file_id: str, path: Path,
                            name: str, thread_ts: str) -> None:
        try:
            result = {} if receipt["indexed"] else await self.index(pid, path, name)
            indexed = bool(receipt["indexed"] or result)
            summary_ts = receipt["summary_ts"]
            if not summary_ts:
                source = result.get("summary", "") if path.suffix.lower() in INDEXED_TYPES | {".csv", ".json", ".log"} else ""
                try:
                    summary = await team_summary(self.engine, "문서 요지·시사점·후속 검토를 각각 한 줄로 정리해라.", source) if source else ""
                except Exception:
                    summary = source
                if not summary:
                    summary = f"{name}\n팀 자료 미러에서 받을 수 있습니다.\n" + (
                        "팀 RAG에 등록했습니다." if indexed else "문서 요약 근거를 확보하지 못했습니다."
                    )
                response = await self.adapter.app.client.chat_postMessage(
                    channel=self.channel, thread_ts=thread_ts, text=f"📎 {escape(summary[:2700])}", unfurl_links=False,
                )
                summary_ts = response["ts"]
            self.store.update_drop_upload(*key, project_id=pid, file_id=file_id, summary_ts=summary_ts, indexed=indexed)
        except Exception:
            LOG.warning("드롭존 요약 게시 보류 (%s)", pid, exc_info=True)
        finally:
            self._finalizing.discard(key)
