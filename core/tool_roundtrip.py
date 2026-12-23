"""Authenticated, bounded exchange of user-approved output revisions."""
from __future__ import annotations

from contextlib import closing
from hashlib import sha256
from io import BytesIO
import asyncio
import json
import subprocess
import tempfile
import os
from pathlib import Path
import re
import secrets
import time
import zipfile

from fastapi import Depends, HTTPException, Request, Response

from . import change_log
from .blackboard import safe_name
from .connect_jobs import online_devices, AUTO_ROUTE
from .db_utils import connect, db_transaction
from .design_ir import DesignIR

ALLOWED = frozenset(".kicad_pro .kicad_sch .kicad_pcb .step .stp .stl .pptx .xlsx .pdf .c .h .eww .ewp".split())
MAX_SIZE = 32*1024*1024


def enabled():
    return os.getenv("RDAX_TOOL_ROUNDTRIP","off") == "on"


def digest(data):
    return sha256(data).hexdigest()


def transfer_name(path):
    if path.parent.parent.name == "ecad" and path.name == "board.kicad_sch":
        return f"{path.parent.name}_board.kicad_sch"
    if path.parent.parent.name == "mcad" and path.name == "assembly.step":
        return f"{path.parent.name}_assembly.step"
    return path.name


def file_id(path):
    name = transfer_name(path)
    if name == path.name and name.endswith(("_assembly.step", "_board.kicad_sch")) and name.startswith("art_"):
        return None  # reserved for per-artifact CAD downloads
    if not enabled() or path.suffix.lower() not in ALLOWED or path.is_symlink() or not path.is_file():
        return None
    if (not re.fullmatch(r"[\w()\[\]-][\w. ()\[\]-]{0,119}",name) or ".." in name
            or name.lower().startswith("_autosave-") or re.match(r"(?i)^(con|aux|nul|prn|com[0-9¹²³]|lpt[0-9¹²³]) *\.",name)
            or path.stat().st_size>MAX_SIZE):
        return None
    return digest(name.encode())


def read_output(path):
    # The file may have grown since it was listed.
    with path.open("rb") as stream:
        data = stream.read(MAX_SIZE + 1)
    if len(data) > MAX_SIZE:
        raise HTTPException(413, "파일은 32 MiB까지 지원합니다.")
    return data


def net_changes(old,new):
    from .schematic_pdf import parse_kicad_net
    def fields(txt):
        data = parse_kicad_net(txt)
        values = {c["refdes"]:c["part_number"] for c in data["components"]}
        return {**values,**{"net:"+n["net_id"]:sorted(n["pins"]) for n in data["nets"]}}
    before,after = fields(old),fields(new)
    return [{"node":k,"before":before.get(k),"after":after.get(k),"state":"unconfirmed"}
            for k in sorted(before.keys()|after.keys()) if before.get(k)!=after.get(k)]


def step_diff(old, new, tool_root=None):
    from .mech_cad import WORKER, cad_env
    from .toolchain_manager import ToolchainManager

    if max(len(old), len(new)) > MAX_SIZE:
        raise ValueError("STEP size")
    # Only self-contained STEP is eligible for native geometry import.
    for data in (old, new):
        if not data.lstrip().startswith(b"ISO-10303-21;") or b"END-ISO-10303-21;" not in data:
            raise ValueError("STEP header")
        if re.search(rb"(?i)\b(?:EXTERNAL_SOURCE|EXTERNALLY_DEFINED_ITEM|DOCUMENT_FILE|EXTERNAL_IDENTIFICATION_ASSIGNMENT)\s*\(|\bREFERENCE\s*;", data):
            return {"geometry_check":"not_run", "reason":"외부 참조가 있는 STEP"}
    tool = ToolchainManager(tool_root or Path.cwd()).detect("cadquery")
    if tool.status != "ok" or tool.source not in ("env", "portable"):
        return {"geometry_check":"not_run", "reason":"CAD 전용 환경 필요"}
    try:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "base.step").write_bytes(old)
            (folder / "revision.step").write_bytes(new)
            subprocess.run([tool.paths["cad_python"], "-I", str(WORKER), "--compare", "--out", tmp],
                           env=cad_env(tmp), cwd=tmp, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           timeout=120, check=True)
            metrics = json.loads((folder / "comparison.json").read_text(encoding="utf-8"))
            return {"geometry_check":"compared", "geometry":metrics}
    except (OSError, subprocess.SubprocessError, ValueError):
        return {"geometry_check":"indeterminate", "reason":"STEP 고체 판독 실패 또는 시간 초과"}


def resolve_output(settings, pid, fid):
    base = settings.workspace_dir.resolve() / safe_name(pid)
    folder = base / "outputs"
    if fid and folder.is_dir() and folder.resolve() == folder:
        for path in folder.iterdir():
            if file_id(path) == fid:
                return path
    folder = base / "artifacts" / "ecad"
    if enabled() and fid and folder.is_dir() and folder.resolve() == folder:
        with closing(connect(settings.db_path)) as conn:
            rows = conn.execute("SELECT artifact_id, data_json FROM artifacts WHERE project_id=? AND artifact_type='hw'", (pid,))
            for aid, raw in rows:
                if not re.fullmatch(r"art_[^/\\]+_hw_v[0-9]+", aid):
                    continue
                path = folder / aid / "board.kicad_sch"
                if digest(transfer_name(path).encode()) != fid or path.resolve() != path:
                    continue
                allowed = json.loads(raw).get("verification", {}).get("ecad", {}).get("files", [])
                if path.name in allowed and file_id(path) == fid:
                    return path
    folder = base / "mcad"
    if enabled() and fid and folder.is_dir() and folder.resolve() == folder:
        with closing(connect(settings.db_path)) as conn:
            rows = conn.execute("SELECT artifact_id, data_json FROM artifacts WHERE project_id=? AND artifact_type='me'", (pid,))
            for aid, raw in rows:
                if not re.fullmatch(r"art_[^/\\]+_me_v[0-9]+", aid):
                    continue
                path = folder / aid / "assembly.step"
                if digest(transfer_name(path).encode()) != fid or path.resolve() != path:
                    continue
                allowed = json.loads(raw).get("verification", {}).get("mcad", {}).get("files", [])
                if path.name in allowed and file_id(path) == fid:
                    return path
    raise HTTPException(404, "파일이 없거나 열 수 없는 형식입니다.")


def lab_revision(old, new):
    from openpyxl import load_workbook

    from .materials import META_SHEET, rdax_measurements

    original = load_workbook(BytesIO(old), read_only=True, keep_links=False)
    try:
        if META_SHEET not in original.sheetnames:
            return None
        metadata = original[META_SHEET]["B1"].value
        if not isinstance(metadata, str):
            return {"status": "INDETERMINATE", "measurements": []}
    finally:
        original.close()
    try:
        rows = rdax_measurements(BytesIO(new), reference_meta=metadata) or {}
    except (TypeError, KeyError, ArithmeticError):
        rows = {}
    # Partial or edited worksheets stay indeterminate until the full lab flow certifies them.
    rules = [r for r in json.loads(metadata).get("rows", []) if r.get("required", True)]
    required = {r.get("metric_id") for r in rules}
    passed = {r.get("metric_id") for r in rows.values() if r["verdict"] == "PASS"}
    status = "INDETERMINATE"
    if any(r["verdict"] == "FAIL" and r.get("metric_id") in required for r in rows.values()):
        status = "FAIL"
    elif required and None not in required and passed >= required:
        status = "PASS"
    return {"status": status, "measurements": [
        {"metric": label, "value": r["value"], "verdict": r["verdict"]} for label, r in rows.items()
    ]}


def compare(suffix,old,new,tool_root=None):
    out = dict(bytes_delta=len(new)-len(old),base=digest(old),revision=digest(new))
    if suffix in (".pptx",".xlsx"):
        def manifest(data):
            with zipfile.ZipFile(BytesIO(data)) as archive:
                files = archive.infolist()
                if len(files)>4096 or sum(f.file_size for f in files)>64*1024*1024:
                    raise ValueError("office size")
                pattern = r"ppt/slides/slide(\d+)\.xml" if suffix==".pptx" else r"xl/worksheets/sheet(\d+)\.xml"
                return {int(m[1]):digest(archive.read(f)) for f in files if (m:=re.fullmatch(pattern,f.filename))}
        before,after = manifest(old),manifest(new)
        out["changed_pages"] = sorted(k for k in before.keys()|after.keys() if before.get(k)!=after.get(k))
        if suffix == ".xlsx":
            out["lab"] = lab_revision(old, new)
    elif suffix in (".c",".h"):
        out.update(lines_delta=len(new.splitlines())-len(old.splitlines()),build="not_run")
    elif suffix in (".kicad_sch", ".kicad_pcb"):
        from .ecad.roundtrip import compare_files
        out.update(compare_files(suffix, old, new, tool_root, net_changes))
    elif suffix in (".step", ".stp"):
        out.update(step_diff(old,new,tool_root))
    elif suffix == ".stl":
        out["geometry_check"] = "not_run"
    return out


def propose(ir,pid,rev,changes):
    for i,change in enumerate(changes):
        node = f"revision:{rev}:{i}"
        if ir.get_node(pid, node) is None:
            ir.upsert_node(pid, node, "RevisionCandidate", change, epistemic_state="unconfirmed")


def approve(ir,pid,rev,index,actor):
    key = f"revision:{rev}:{index}"
    node = ir.get_node(pid,key)
    if not node or node["epistemic_state"]!="unconfirmed":
        raise ValueError("승인할 후보가 없습니다.")
    change = node["payload"]
    target = change["node"]
    is_net = target.startswith("net:")
    ecad_target = ("ecad:Net:" + target[4:]) if is_net else ("ecad:Part:" + target)
    target = ecad_target if ir.get_node(pid, ecad_target) else target
    field = "pins" if is_net else "value"
    original = ir.get_node(pid,target)
    if not original or original["payload"].get(field)!=change["before"] or change["after"] is None:
        raise ValueError("기준값 충돌 또는 미등록 부품입니다.")
    ir.upsert_node(pid,target,original["node_type"],{**original["payload"],field:change["after"]},
                   epistemic_state=original["epistemic_state"],source_refs=original["source_refs"])
    ir.resolve_conflict(pid,target,field,change["after"],decided_by=actor,note=key)
    ir.upsert_node(pid,key,"RevisionCandidate",{**change,"state":"verified","by":actor},epistemic_state="verified")
    return ir.propagate_change(pid,[target])


def install(app,settings,owner,identify,can_read,project_or_404,need,rate_limited,prefs,offline_after):
    db = settings.db_path
    with closing(connect(db)) as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS tool_transfers(
            token TEXT PRIMARY KEY, revision TEXT UNIQUE, project_id TEXT, device TEXT, email TEXT,
            name TEXT, sha TEXT, created REAL, state TEXT, base BLOB, edited BLOB, diff TEXT);
        CREATE INDEX IF NOT EXISTS tool_queue ON tool_transfers(device,state,created);
        """)
    worker = "/api/worker/connect/files"
    files = "/api/projects/{project_id}/files"

    def check(email,pid):
        if not enabled() or not can_read(email,pid):
            raise HTTPException(403)
        project_or_404(pid)

    def resolve(pid,fid):
        return resolve_output(settings,pid,fid)

    @app.post(files+"/{file_id}/open-on-pc",dependencies=[Depends(rate_limited)])
    def enqueue(project_id:str,file_id:str,request:Request):
        email = owner(request)
        check(email,project_id)
        path = resolve(project_id,file_id)
        route = prefs.selected_pc(email)
        with closing(connect(db)) as conn, db_transaction(conn):
            devices = [r for r in online_devices(conn,email,offline_after) if route in ("",None,AUTO_ROUTE,r["id"])]
            if not devices:
                raise HTTPException(409,"내 PC의 Connect 버전과 온라인 상태를 확인하세요.")
            if conn.execute("SELECT count(*) FROM tool_transfers WHERE device=? AND state='pending' AND created>?",
                            (devices[0]["id"], time.time()-600)).fetchone()[0] >= 8:
                raise HTTPException(429, "대기 중인 PC 파일 요청을 먼저 처리하세요.")
            rev = secrets.token_hex(16)
            data = read_output(path)
            conn.execute("DELETE FROM tool_transfers WHERE edited IS NULL AND created<?",(time.time()-86400,))
            conn.execute("INSERT INTO tool_transfers VALUES(?,?,?,?,?,?,?,?,?,?,NULL,NULL)",
                (secrets.token_hex(32),rev,project_id,devices[0]["id"],email,transfer_name(path),digest(data),time.time(),"pending",data))
        return {"revision":rev,"hostname":devices[0]["hostname"]}

    @app.post(worker+"/pending")
    def pending(request:Request):
        with closing(connect(db)) as conn:
            user = identify(conn,request)
            row = conn.execute("SELECT token,name,sha,revision,project_id FROM tool_transfers WHERE device=? AND email=? AND state='pending' AND created>? ORDER BY created LIMIT 1",
                               (user["id"],user["email"],time.time()-600)).fetchone()
            if not row or not enabled():
                return {}
            check(user["email"],row["project_id"])
            return dict(ticket=row["token"],name=row["name"],sha256=row["sha"],revision=row["revision"],
                        project_id=digest(row["project_id"].encode())[:32])

    def transfer(conn,request,ticket,state,ttl):
        user = identify(conn,request)
        row = conn.execute("SELECT * FROM tool_transfers WHERE token=? AND device=? AND email=? AND created>?",
                           (ticket,user["id"],user["email"],time.time()-ttl)).fetchone()
        if row and row["state"] not in (state if isinstance(state, tuple) else (state,)):
            row = None
        if not row:
            raise HTTPException(410)
        check(user["email"],row["project_id"])
        return row

    @app.post(worker+"/{ticket}/download")
    def download(ticket:str,request:Request):
        with closing(connect(db)) as conn,conn:
            row = transfer(conn,request,ticket,"pending",600)
            if not conn.execute("UPDATE tool_transfers SET state='opened' WHERE token=? AND state='pending'",(ticket,)).rowcount:
                raise HTTPException(410)
            return Response(row["base"],media_type="application/octet-stream",headers={"Cache-Control":"no-store"})

    @app.post(worker+"/{ticket}/revision")
    async def revision(ticket:str,base_sha256:str,request:Request):
        if not re.fullmatch(r"[0-9a-f]{64}", base_sha256):
            raise HTTPException(400, "기준 해시 형식이 올바르지 않습니다.")
        with closing(connect(db)) as conn:
            row = transfer(conn, request, ticket, ("opened", "saved"), 86400)
        if row["sha"] != base_sha256:
            raise HTTPException(409, "기준 해시가 다릅니다.")
        buf = bytearray()
        async for chunk in request.stream():
            if len(buf) + len(chunk) > MAX_SIZE:
                raise HTTPException(413)
            buf.extend(chunk)
        if not buf:
            raise HTTPException(400)
        pid = row["project_id"]
        content = bytes(buf)
        fid = digest(row["name"].encode())
        if row["state"] != "saved":
            try:
                diff = await asyncio.to_thread(compare, Path(row["name"]).suffix.lower(), row["base"], content,
                                               settings.data_dir / "toolchains")
            except (ValueError, zipfile.BadZipFile, RuntimeError) as exc:
                raise HTTPException(422, "파일 형식 확인 필요") from exc

        with closing(connect(db)) as conn, db_transaction(conn):
            row = transfer(conn, request, ticket, ("opened", "saved"), 86400)
            if row["state"] == "saved":
                diff = json.loads(row["diff"])
                if diff["revision"] != digest(content):
                    raise HTTPException(409, "이미 다른 수정본이 저장됐습니다.")
            else:
                try:
                    diff["conflict"] = digest(read_output(resolve(pid, fid))) != base_sha256
                except (FileNotFoundError, HTTPException):
                    diff["conflict"] = True
                conn.execute("UPDATE tool_transfers SET state='saved',edited=?,diff=?,base=NULL WHERE token=?",
                             (content, json.dumps(diff), ticket))
                with change_log.acting(row["email"], via="pc"):
                    change_log.write(conn, entity="pc_revision", action="create", area="file", label="내 PC 수정본", project_id=pid,
                                     entity_id=row["revision"], title=row["name"], verb="올림",
                                     summary="원본이 그 사이 바뀌어 따로 보관했습니다." if diff["conflict"] else "")
        if not diff["conflict"] and diff.get("candidates"):
            with closing(DesignIR(db)) as ir:
                propose(ir, pid, row["revision"], diff["candidates"])
        return {"conflict": diff["conflict"]}

    @app.get(files+"/revisions")
    def revisions(project_id:str,request:Request):
        email = owner(request)
        check(email,project_id)
        with closing(connect(db)) as conn:
            return [{"revision":r["revision"],"name":r["name"],"diff":json.loads(r["diff"])} for r in conn.execute(
                "SELECT revision,name,diff FROM tool_transfers WHERE project_id=? AND email=? AND state='saved' ORDER BY created DESC LIMIT 30",
                (project_id,email))]

    @app.post(files+"/revisions/{revision}/{index}/approve",dependencies=[Depends(need("manage_artifacts"))])
    def accept(project_id:str,revision:str,index:int,request:Request):
        email = owner(request)
        check(email,project_id)
        with closing(connect(db)) as conn:
            row = conn.execute("SELECT sha,name,diff FROM tool_transfers WHERE project_id=? AND revision=? AND email=? AND state='saved'",
                               (project_id,revision,email)).fetchone()
            if not row or json.loads(row["diff"])["conflict"] or digest(read_output(resolve(project_id,digest(row["name"].encode()))))!=row["sha"]:
                raise HTTPException(409,"기준 판이 달라졌습니다.")
        with closing(DesignIR(db)) as ir:
            node = ir.get_node(project_id, f"revision:{revision}:{index}") or {}
            try:
                out = approve(ir,project_id,revision,index,email)
            except ValueError as exc:
                raise HTTPException(409,str(exc)) from exc
        change = node["payload"]
        what = f"배선 {change['node'][4:]}" if change["node"].startswith("net:") else f"부품 {change['node']}"
        with closing(connect(db)) as conn, conn:
            change_log.write(conn, entity="pc_revision", action="approve", area="command", label="내 PC 수정본", project_id=project_id,
                             entity_id=revision, title=row["name"], verb="값 확정",
                             changes=[change_log.change(what, change["before"], change["after"])])
        return out

    @app.get(files+"/revisions/{revision}/download")
    def download_revision(project_id:str,revision:str,request:Request):
        from urllib.parse import quote
        email = owner(request)
        check(email,project_id)
        with closing(connect(db)) as conn:
            row = conn.execute("SELECT edited,name FROM tool_transfers WHERE project_id=? AND email=? AND revision=? AND state='saved'",
                               (project_id,email,revision)).fetchone()
            if not row:
                raise HTTPException(404)
            return Response(row["edited"],media_type="application/octet-stream",headers={
                "Content-Disposition":"attachment; filename*=UTF-8''"+quote(row["name"]),
                "X-Content-Type-Options":"nosniff","Cache-Control":"no-store"})

    @app.post(worker+"/{ticket}/decline")
    def decline(ticket:str,request:Request):
        with closing(connect(db)) as conn,conn:
            transfer(conn,request,ticket,"pending",600)
            conn.execute("DELETE FROM tool_transfers WHERE token=? AND state='pending'",(ticket,))
            return {"ok":True}
