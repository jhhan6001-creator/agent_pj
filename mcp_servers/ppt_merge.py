"""코어 PR 4 · 슬라이드 매니페스트 해시, 3-Way 부분 정정, 대외 공유본 OOXML 정화기.

- 장 해시: 슬라이드 XML(C14N 정규화) + 그 장이 참조하는 이미지 바이트 해시. 발표자 노트는 제외한다.
- 부분 정정(P02): 대상 장만 다시 그린다. 현재 해시가 생성 당시 해시와 같으면 교체하고,
  담당자가 손으로 고쳐 해시가 다르면 원본 장을 그대로 두고 바로 뒤에 `Nb (AX 정정안)` 장을 끼운 뒤 차이를 보고한다.
  대상이 아닌 장은 XML 을 건드리지 않는다 (python-pptx 가 만든 파일은 바이트 동일).
- 대외 정화(visibility == "external"): 숨김 장 · 발표자 노트 · 내장 개체(ppt/embeddings) · 메모 ·
  내부 URL/파일 링크 · 대외 허용되지 않은 그림 · 작성자 메타데이터를 제거하고, 다시 열어 남은 위반을 검사한다.
"""
from __future__ import annotations

import difflib
import hashlib
import ipaddress
import zipfile
from pathlib import Path
from typing import Any, Callable, Iterable, Optional
from urllib.parse import urlparse

from lxml import etree
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.oxml.ns import qn

from core.schemas import SlideDeckSpec, SlideItem
from mcp_servers.ppt_audit import slide_text

R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_PRIVATE_SUFFIXES = (".local", ".lan", ".internal", ".corp", ".intranet", ".home", ".localdomain")


# ================================================================ 장 해시 · 매니페스트
def slide_hash(slide: Any) -> str:
    h = hashlib.sha256()
    h.update(etree.tostring(slide._element, method="c14n"))
    for rid in sorted(slide.part.rels):
        rel = slide.part.rels[rid]
        if rel.is_external or rel.reltype != RT.IMAGE:
            continue
        h.update(rid.encode())
        h.update(hashlib.sha256(rel.target_part.blob).digest())
    return h.hexdigest()


def slide_xml_id(slide: Any) -> int:
    return int(slide.slide_id)


def manifest_entries(pptx_path: Path, keys: list[str], slide_nos: list[int],
                     figure_ids: dict[str, list[str]], origins: Optional[dict[str, str]] = None) -> list[dict[str, Any]]:
    """pptx 의 장 순서대로 매니페스트 행을 만든다. keys[i] 는 i번째 장의 키."""
    prs = Presentation(str(pptx_path))
    out = []
    for pos, (slide, key, no) in enumerate(zip(prs.slides, keys, slide_nos), start=1):
        out.append({"slide_key": key, "slide_no": no, "position": pos, "slide_xml_id": slide_xml_id(slide),
                    "generated_hash": slide_hash(slide), "figure_ids": figure_ids.get(key, []),
                    "origin": (origins or {}).get(key, "generated")})
    return out


# ================================================================ 슬라이드 조작
def _sld_ids(prs: Any) -> Any:
    return prs.slides._sldIdLst


def _remove_slide(prs: Any, sld_id_el: Any) -> None:
    rid = sld_id_el.get(qn("r:id"))
    prs.part.drop_rel(rid)
    _sld_ids(prs).remove(sld_id_el)


def _move_last_to(prs: Any, index: int) -> None:
    lst = _sld_ids(prs)
    el = list(lst)[-1]
    lst.remove(el)
    lst.insert(index, el)


def _find_slide(prs: Any, xml_id: int) -> tuple[Optional[int], Optional[Any]]:
    slides = list(prs.slides)
    for i, s in enumerate(slides):
        if int(s.slide_id) == xml_id:
            return i, s
    return None, None


def _text_diff(old: str, new: str) -> list[str]:
    return [ln for ln in difflib.unified_diff(old.splitlines(), new.splitlines(), "현재본", "AX 정정안", lineterm="", n=0)
            if not ln.startswith(("---", "+++", "@@"))][:40]


def partial_update(base_pptx: Path, out_pptx: Path, manifest: dict[str, Any], deck: SlideDeckSpec,
                   target_nos: Iterable[int], render_one: Callable[[Any, SlideItem, int], Any],
                   figure_ids: Optional[dict[int, list[str]]] = None) -> dict[str, Any]:
    """3-Way 부분 정정. render_one(prs, item, page) 는 prs 끝에 새 장을 그리고 SlideRenderInfo 를 돌려준다.
    반환: replaced · inserted · preserved · skipped · diffs · manifest(새 매니페스트 행)."""
    prs = Presentation(str(base_pptx))
    by_key = {s["slide_key"]: s for s in manifest.get("slides", [])}
    items = {s.slide_no: s for s in deck.slides}
    figure_ids = figure_ids or {}
    replaced: list[int] = []
    inserted: list[str] = []
    skipped: list[dict[str, Any]] = []
    diffs: dict[str, list[str]] = {}
    infos: dict[str, Any] = {}
    new_rows: dict[str, dict[str, Any]] = {}

    for no in sorted(set(int(n) for n in target_nos)):
        item = items.get(no)
        row = by_key.get(str(no))
        if item is None:
            skipped.append({"slide_no": no, "reason": "spec_missing"})
            continue
        if row is None:
            skipped.append({"slide_no": no, "reason": "not_in_manifest"})
            continue
        idx, old = _find_slide(prs, int(row["slide_xml_id"]))
        if old is None:
            skipped.append({"slide_no": no, "reason": "removed_by_user"})
            continue
        current = slide_hash(old)
        if current == row["generated_hash"]:
            info = render_one(prs, item, idx + 1)
            xid = int(list(prs.slides)[-1].slide_id)
            _move_last_to(prs, idx)
            old_el = list(_sld_ids(prs))[idx + 1]
            _remove_slide(prs, old_el)
            replaced.append(no)
            infos[str(no)] = info
            new_rows[str(no)] = {"slide_no": no, "origin": "generated", "figure_ids": figure_ids.get(no, []), "xid": xid}
        else:
            # 이전 정정안(Nb)이 손대지 않은 채 남아 있으면 그 장을 새 정정안으로 바꾸고, 아니면 새 키로 덧붙인다
            key, prev_alt_idx = f"{no}b", None
            n = 2
            while key in by_key:
                prow = by_key[key]
                pidx, pslide = _find_slide(prs, int(prow["slide_xml_id"]))
                if pslide is not None and prow.get("origin") == "ax_correction" \
                        and slide_hash(pslide) == prow["generated_hash"]:
                    prev_alt_idx = pidx
                    break
                if pslide is None:
                    break
                key = f"{no}b{n}"
                n += 1
            alt = item.model_copy(deep=True)
            alt.action_title = f"[{key} AX 정정안] {item.action_title}"
            at = prev_alt_idx if prev_alt_idx is not None else idx + 1
            info = render_one(prs, alt, at + 1)
            xid = int(list(prs.slides)[-1].slide_id)
            _move_last_to(prs, at)
            if prev_alt_idx is not None:
                _remove_slide(prs, list(_sld_ids(prs))[at + 1])
            new_slide = list(prs.slides)[at]
            diffs[key] = _text_diff(slide_text(old), slide_text(new_slide))
            inserted.append(key)
            infos[key] = info
            new_rows[key] = {"slide_no": no, "origin": "ax_correction", "figure_ids": figure_ids.get(no, []),
                             "xid": xid}

    out_pptx.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out_pptx))

    # 새 매니페스트: 손대지 않은 장은 생성 당시 해시를 그대로 이어 받아 수동 편집 판별을 유지한다.
    prs2 = Presentation(str(out_pptx))
    old_by_xml = {int(s["slide_xml_id"]): s for s in manifest.get("slides", [])}
    new_by_xml = {v["xid"]: k for k, v in new_rows.items()}
    rows: list[dict[str, Any]] = []
    for pos, slide in enumerate(prs2.slides, start=1):
        xid = slide_xml_id(slide)
        key = new_by_xml.get(xid)
        if key is None:
            prev = old_by_xml.get(xid)
            if prev is not None:
                rows.append({**prev, "position": pos})
            else:  # 사용자가 직접 넣은 장: 생성 해시가 없으므로 항상 수동 편집으로 본다
                rows.append({"slide_key": f"user{xid}", "slide_no": 0, "position": pos, "slide_xml_id": xid,
                             "generated_hash": "", "figure_ids": [], "origin": "user"})
            continue
        nr = new_rows[key]
        rows.append({"slide_key": key, "slide_no": nr["slide_no"], "position": pos, "slide_xml_id": xid,
                     "generated_hash": slide_hash(slide), "figure_ids": nr["figure_ids"], "origin": nr["origin"]})
    preserved = [r["slide_key"] for r in rows if r["slide_key"] not in new_rows]
    return {"replaced": replaced, "inserted": inserted, "preserved": preserved, "skipped": skipped,
            "diffs": diffs, "manifest": rows, "infos": infos}


# ================================================================ 대외 공유본 정화
def is_public_url(url: str) -> bool:
    try:
        u = urlparse(url)
    except ValueError:
        return False
    if u.scheme not in ("http", "https") or not u.hostname:
        return False
    host = u.hostname.lower()
    if host == "localhost" or "." not in host or host.endswith(_PRIVATE_SUFFIXES):
        return False
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return True
    return not (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_unspecified)


def _ref_count(part: Any, rid: str) -> int:
    return len([r for r in part._element.xpath("//@r:id | //@r:embed | //@r:link") if r == rid])


def _remove_shape(shape: Any) -> None:
    el = shape._element
    el.getparent().remove(el)


def _image_sha(shape: Any) -> str:
    try:
        return hashlib.sha256(shape.image.blob).hexdigest()
    except Exception:  # noqa: BLE001
        return ""


def _iter_pictures(shapes: Any) -> Iterable[Any]:
    for shp in list(shapes):
        if shp.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from _iter_pictures(shp.shapes)
        elif shp.shape_type == MSO_SHAPE_TYPE.PICTURE:
            yield shp


def _strip_app_props(pptx_path: Path) -> None:
    """docProps/app.xml 의 Company · Manager · HyperlinkBase 를 지운다 (python-pptx 가 다루지 않는 부분)."""
    tmp = pptx_path.with_suffix(".tmp.pptx")
    with zipfile.ZipFile(pptx_path) as zin, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
        for info in zin.infolist():
            data = zin.read(info.filename)
            if info.filename == "docProps/app.xml":
                try:
                    root = etree.fromstring(data)
                    for el in list(root):
                        if etree.QName(el).localname in ("Company", "Manager", "HyperlinkBase"):
                            root.remove(el)
                    data = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
                except etree.XMLSyntaxError:
                    pass
            zout.writestr(info, data)
    tmp.replace(pptx_path)


def sanitize_external(src_pptx: Path, out_pptx: Path, picture_allowed: Callable[[str], bool]) -> dict[str, Any]:
    prs = Presentation(str(src_pptx))
    removed = {"hidden_slides": 0, "notes": 0, "embedded_objects": 0, "comments": 0, "links": 0, "pictures": 0}

    for sld in list(_sld_ids(prs)):
        slide = prs.part.related_slide(sld.get(qn("r:id")))
        if slide._element.get("show") in ("0", "false"):
            _remove_slide(prs, sld)
            removed["hidden_slides"] += 1

    for slide in prs.slides:
        part = slide.part
        for rid, rel in list(part.rels.items()):
            if rel.reltype == RT.NOTES_SLIDE:
                part._rels.pop(rid)
                removed["notes"] += 1
            elif rel.reltype.endswith(("/comments", "/threadedComment")):
                part._rels.pop(rid)
                removed["comments"] += 1
        for shp in list(slide.shapes):
            if shp.shape_type in (MSO_SHAPE_TYPE.EMBEDDED_OLE_OBJECT, MSO_SHAPE_TYPE.LINKED_OLE_OBJECT):
                _remove_shape(shp)
                removed["embedded_objects"] += 1
        for pic in list(_iter_pictures(slide.shapes)):
            if not picture_allowed(_image_sha(pic)):
                _remove_shape(pic)
                removed["pictures"] += 1
        for el in slide._element.iter(qn("a:hlinkClick"), qn("a:hlinkHover")):
            rid = el.get(f"{{{R_NS}}}id")
            rel = part.rels.get(rid) if rid else None
            if rel is not None and (not rel.is_external or not is_public_url(rel.target_ref)):
                el.getparent().remove(el)
                removed["links"] += 1
        for rid, rel in list(part.rels.items()):
            if rel.reltype == RT.HYPERLINK and not is_public_url(rel.target_ref if rel.is_external else ""):
                part._rels.pop(rid)
            elif (not rel.is_external and rel.reltype in (RT.OLE_OBJECT, RT.PACKAGE)) or (
                    not rel.is_external and str(rel.target_part.partname).startswith("/ppt/embeddings/")):
                part._rels.pop(rid)
            elif rel.reltype == RT.IMAGE and _ref_count(part, rid) == 0:
                part._rels.pop(rid)

    # 차트가 품은 엑셀 원본 (c:externalData) 과 발표 단위 메모 작성자
    for part in list(prs.part.package.iter_parts()):
        if str(part.partname).startswith("/ppt/charts/") and hasattr(part, "_element"):
            for ext in list(part._element.iter(qn("c:externalData"))):
                ext.getparent().remove(ext)
            for rid, rel in list(part.rels.items()):
                if not rel.is_external and str(rel.target_part.partname).startswith("/ppt/embeddings/"):
                    part._rels.pop(rid)
                    removed["embedded_objects"] += 1
    for rid, rel in list(prs.part.rels.items()):
        if rel.reltype.endswith(("/commentAuthors", "/authors")):
            prs.part._rels.pop(rid)

    cp = prs.core_properties
    for attr in ("author", "last_modified_by", "comments", "keywords", "category", "subject", "identifier",
                 "content_status"):
        try:
            setattr(cp, attr, "")
        except (AttributeError, ValueError):
            pass
    out_pptx.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out_pptx))
    _strip_app_props(out_pptx)
    violations = verify_external(out_pptx, picture_allowed)
    return {"removed": removed, "violations": violations, "path": str(out_pptx)}


def verify_external(pptx_path: Path, picture_allowed: Callable[[str], bool]) -> list[str]:
    """정화본을 다시 열어 남은 위반을 나열한다. 빈 목록이어야 대외 공유 가능."""
    v: list[str] = []
    with zipfile.ZipFile(pptx_path) as z:
        names = z.namelist()
        if any(n.startswith("ppt/embeddings/") for n in names):
            v.append("embedded_object_left")
        if any(n.startswith("ppt/notesSlides/") for n in names):
            v.append("notes_left")
        if any(n.startswith(("ppt/comments/", "ppt/commentAuthors")) for n in names):
            v.append("comments_left")
        if "docProps/app.xml" in names:
            root = etree.fromstring(z.read("docProps/app.xml"))
            if any(etree.QName(el).localname in ("Company", "Manager") and (el.text or "").strip() for el in root):
                v.append("company_metadata_left")
    prs = Presentation(str(pptx_path))
    if (prs.core_properties.author or "").strip() or (prs.core_properties.last_modified_by or "").strip():
        v.append("author_metadata_left")
    for pos, slide in enumerate(prs.slides, start=1):
        if slide._element.get("show") in ("0", "false"):
            v.append(f"hidden_slide_left:{pos}")
        for rel in slide.part.rels.values():
            if rel.reltype == RT.HYPERLINK and not is_public_url(rel.target_ref if rel.is_external else ""):
                v.append(f"internal_link_left:{pos}")
        for pic in _iter_pictures(slide.shapes):
            if not picture_allowed(_image_sha(pic)):
                v.append(f"picture_not_cleared:{pos}")
    return v


__all__ = ["slide_hash", "manifest_entries", "partial_update", "sanitize_external", "verify_external",
           "is_public_url"]
