"""3-Tier 멀티모달 RAG MCP 서버 (명세서 v0.2 4장).

    python mcp_servers/rag_server.py      # stdio MCP 서버로 실행 (보통 core/mcp_client.py 가 자동 실행)

수집: PDF → PyMuPDF 페이지 PNG / PPTX → PowerPoint COM(→ LibreOffice) PNG, 둘 다 안 되면 python-pptx 텍스트·표 추출
구조화: 페이지 PNG + 추출 텍스트 → Vision 모델(기본 Gemini Flash)이 표·그래프·도면까지 마크다운으로
저장: Qdrant Local(data/qdrant_local) 컬렉션 rd_ax_knowledge, 3-Tier 메타데이터
검색 보안: tier=project 는 항상 project_id 일치 조건을 강제
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import math
import random
import re
import sys
import time
import uuid
from pathlib import Path
from typing import Any, Optional

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.blackboard import is_test_source, safe_name  # noqa: E402
from core.change_log import derived  # noqa: E402
from core.db_utils import is_test_env  # noqa: E402
from core.mcp_response import guarded  # noqa: E402
from core.config import PROJECT_ROOT, Settings, load_settings  # noqa: E402
from core.llm_clients import LLMClientProtocol  # noqa: E402
from core.ops_store import rag_doc_id  # noqa: E402
from core.retrieval import bm25_scores, diverse_top, query_coverage  # noqa: E402
from core.fts_index import (  # noqa: E402
    FtsIndex, Viewer, authority_rrf, authority_weight, part_match_level, sha256_file,
)

log = logging.getLogger("rdax.rag")

TIERS = ("company", "project", "domain")
DOMAINS = ("general", "hw", "fw", "me", "regulatory")
GLOBAL = "GLOBAL"
CHUNK_CHARS = 1800
CHUNK_OVERLAP = 180
EMBED_BATCH = 32
PARSE_CONCURRENCY = 4
MIN_FIGURE_PX = 120
MAX_FIGURES_PER_DOC = 16

RAG_QUERY_EXPAND_PROMPT = """\
너는 뷰티디바이스 선행연구 지식창고의 공학 검색 의도 확장기다.
사용자 질의에서 핵심 물리/회로/제어/기구/소재/임상 동의어와 영문 전문 용어(약어 포함)를 보강한
단일 검색 질의 문자열(한국어+영문 핵심 키워드, 120자 이내)만 한 줄로 출력하라. 부연 설명은 쓰지 마라."""

PARSE_PROMPT = """\
너는 뷰티디바이스 선행연구 문서를 지식창고용으로 구조화하는 분석가다.
이미지는 문서의 한 페이지다. 아래 규칙으로 한국어 Markdown 을 작성하라.
1. 본문 핵심 내용을 빠짐없이 요약한다 (제목은 ## 로).
2. 표는 모든 항목과 수치를 Markdown Table 로 그대로 옮긴다. 단위를 유지한다.
3. 그래프·파형·회로도·기구 도면·블록도는 '### 그림:' 아래에 무엇을 나타내는지, 축/단위, 핵심 수치와 경향, 물리적 의미를 설명한다.
4. 읽을 수 없는 부분은 추측하지 말고 [판독 불가] 로 표시한다.
설명 외의 머리말 없이 Markdown 만 출력한다."""


# ======================================================================= 임베딩
class Embedder:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.provider, self.model = settings.resolve_embedding()
        self.dim = settings.embedding_dim
        self._client: Any = None

    @property
    def collection(self) -> str:
        base = self.settings.rag_collection
        return base if self.provider == "gemini" else f"{base}_{self.provider}"

    async def embed(self, texts: list[str], *, query: bool = False) -> list[list[float]]:
        out: list[list[float]] = []
        for i in range(0, len(texts), EMBED_BATCH):
            out.extend(await self._embed_with_retry(texts[i:i + EMBED_BATCH], query))
        return out

    async def _embed_with_retry(self, texts: list[str], query: bool) -> list[list[float]]:
        """503 과부하 등 일시 장애 재시도. (임베딩은 벡터 공간이 달라 다른 제공사로 대체하지 않음)"""
        from core.llm_clients import is_transient_error

        retries = max(0, self.settings.llm_max_retries)
        for attempt in range(retries + 1):
            try:
                return await self._embed_batch(texts, query)
            except Exception as exc:  # noqa: BLE001
                if attempt >= retries or not is_transient_error(exc):
                    raise
                delay = self.settings.llm_retry_base_s * (2 ** attempt) + random.uniform(0, 1)
                log.warning("임베딩 일시 장애(%s). %.1f초 후 재시도 %d/%d", exc, delay, attempt + 1, retries)
                await asyncio.sleep(delay)
        raise RuntimeError("unreachable")

    async def _embed_batch(self, texts: list[str], query: bool) -> list[list[float]]:
        if self.provider == "mock":
            return [_hash_embed(t, self.dim) for t in texts]
        if self.provider == "gemini":
            from google import genai
            from google.genai import types

            if self._client is None:
                self._client = genai.Client(api_key=self.settings.api_keys.get("gemini"))
            resp = await self._client.aio.models.embed_content(
                model=self.model, contents=texts,
                config=types.EmbedContentConfig(
                    output_dimensionality=self.dim,
                    task_type="RETRIEVAL_QUERY" if query else "RETRIEVAL_DOCUMENT",
                ),
            )
            return [_normalize(list(e.values)) for e in resp.embeddings]
        if self.provider == "openai":
            import openai

            if self._client is None:
                self._client = openai.AsyncOpenAI(api_key=self.settings.api_keys.get("openai"))
            resp = await self._client.embeddings.create(model=self.model, input=texts, dimensions=self.dim)
            return [_normalize(list(d.embedding)) for d in resp.data]
        raise ValueError(f"알 수 없는 임베딩 제공사: {self.provider}")


def _normalize(vec: list[float]) -> list[float]:
    n = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / n for v in vec]


def _hash_embed(text: str, dim: int) -> list[float]:
    """API 없이 쓰는 문자 bigram 해시 임베딩 (드라이런/테스트용, 어휘 겹침 기반 유사도)."""
    vec = [0.0] * dim
    t = re.sub(r"\s+", " ", text.lower())
    grams = [t[i:i + 2] for i in range(max(len(t) - 1, 1))] + t.split()
    for g in grams:
        h = int(hashlib.md5(g.encode("utf-8")).hexdigest(), 16)
        vec[h % dim] += 1.0 if (h >> 8) & 1 else -1.0
    return _normalize(vec)


# ======================================================================= 페이지 추출
class PageImage:
    def __init__(self, page_no: int, image_path: Optional[Path], text: str,
                 figures: Optional[list[Path]] = None):
        self.page_no = page_no
        self.image_path = image_path
        self.text = text
        self.figures = figures or []


def extract_pdf_figures(pdf_path: Path, fig_dir: Path, stem: str,
                        min_px: int = MIN_FIGURE_PX, max_count: int = MAX_FIGURES_PER_DOC) -> dict[int, list[Path]]:
    """PDF 내장 래스터 도면·그래프 이미지를 페이지별로 추출해 `<workspace>/<project>/figures/`에 저장한다.
    아이콘·로고 같은 초소형 이미지(`min_px` 미만)는 제외한다."""
    import pymupdf

    by_page: dict[int, list[Path]] = {}
    saved = 0
    seen_xrefs: set[int] = set()
    with pymupdf.open(str(pdf_path)) as doc:
        for page_no, page in enumerate(doc, start=1):
            if saved >= max_count:
                break
            for fig_idx, img_info in enumerate(page.get_images(full=True), start=1):
                if saved >= max_count:
                    break
                xref = int(img_info[0])
                if xref in seen_xrefs:
                    continue
                seen_xrefs.add(xref)
                try:
                    pix = pymupdf.Pixmap(doc, xref)
                    if pix.width < min_px or pix.height < min_px:
                        continue
                    if pix.n - pix.alpha > 3:  # CMYK → RGB 변환
                        pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
                    fig_dir.mkdir(parents=True, exist_ok=True)
                    out_png = fig_dir / f"{stem}_p{page_no}_fig{fig_idx}.png"
                    pix.save(str(out_png))
                    by_page.setdefault(page_no, []).append(out_png)
                    saved += 1
                except Exception:  # noqa: BLE001
                    continue
    return by_page


def pdf_pages(pdf_path: Path, out_dir: Path, stem: str, dpi: int,
              fig_dir: Optional[Path] = None) -> list[PageImage]:
    import pymupdf

    out_dir.mkdir(parents=True, exist_ok=True)
    figs_by_page = extract_pdf_figures(pdf_path, fig_dir, stem) if fig_dir is not None else {}
    pages = []
    with pymupdf.open(str(pdf_path)) as doc:
        for i, page in enumerate(doc, start=1):
            png = out_dir / f"{stem}_p{i}.png"
            page.get_pixmap(dpi=dpi).save(str(png))
            pages.append(PageImage(i, png, page.get_text("text") or "", figs_by_page.get(i, [])))
    return pages


def pptx_text_pages(pptx_path: Path) -> list[PageImage]:
    """python-pptx 폴백: 슬라이드별 텍스트 + 표(Markdown)."""
    from pptx import Presentation

    prs = Presentation(str(pptx_path))
    pages = []
    for i, slide in enumerate(prs.slides, start=1):
        lines: list[str] = []
        for shape in slide.shapes:
            if getattr(shape, "has_table", False) and shape.has_table:
                rows = [[c.text.strip().replace("\n", " ") for c in r.cells] for r in shape.table.rows]
                if rows:
                    lines.append("| " + " | ".join(rows[0]) + " |")
                    lines.append("|" + "---|" * len(rows[0]))
                    lines.extend("| " + " | ".join(r) + " |" for r in rows[1:])
            elif getattr(shape, "has_text_frame", False) and shape.has_text_frame:
                txt = shape.text_frame.text.strip()
                if txt:
                    lines.append(txt)
        if slide.has_notes_slide:
            notes = slide.notes_slide.notes_text_frame.text.strip()
            if notes:
                lines.append(f"(발표자 노트) {notes}")
        pages.append(PageImage(i, None, "\n".join(lines)))
    return pages


def pptx_pages(pptx_path: Path, out_dir: Path, stem: str) -> tuple[list[PageImage], str]:
    """PPTX → 슬라이드 PNG(+텍스트). (페이지, 방법) 방법: powerpoint | libreoffice | text"""
    from mcp_servers.ppt_render import export_slides_png

    texts = pptx_text_pages(pptx_path)
    pngs, method = export_slides_png(pptx_path, out_dir / f"_{stem}_tmp")
    if not pngs:
        return texts, "text"
    pages = []
    for i, png in enumerate(pngs, start=1):
        dest = out_dir / f"{stem}_p{i}.png"
        dest.parent.mkdir(parents=True, exist_ok=True)
        png.replace(dest)
        text = texts[i - 1].text if i - 1 < len(texts) else ""
        pages.append(PageImage(i, dest, text))
    try:
        (out_dir / f"_{stem}_tmp").rmdir()
    except OSError:
        pass
    return pages, method


def _split_blocks_preserving_tables(text: str) -> list[str]:
    """Markdown 표(`| ... |`)가 청크 경계에서 쪼개지지 않도록 원자 블록으로 묶어 문단 리스트로 나눈다."""
    blocks: list[str] = []
    cur: list[str] = []
    in_table = False
    for line in text.splitlines():
        is_tbl = line.lstrip().startswith("|")
        if is_tbl:
            if not in_table and cur:
                joined = "\n".join(cur).strip()
                if joined:
                    blocks.extend(p.strip() for p in re.split(r"\n(?=#)|\n\n", joined) if p.strip())
                cur = []
            in_table = True
            cur.append(line)
        else:
            if in_table:
                tbl = "\n".join(cur).strip()
                if tbl:
                    blocks.append(tbl)
                cur = []
                in_table = False
            cur.append(line)
    if cur:
        joined = "\n".join(cur).strip()
        if joined:
            if in_table:
                blocks.append(joined)
            else:
                blocks.extend(p.strip() for p in re.split(r"\n(?=#)|\n\n", joined) if p.strip())
    return blocks


def chunk_text(text: str, size: int = CHUNK_CHARS, overlap: int = CHUNK_OVERLAP) -> list[str]:
    """Markdown 표 보존 + 문맥 오버랩(`overlap`) 청킹.
    단일 표가 `size`보다 길어도 헤더 행을 유지한 채 행 단위로 안전하게 나눈다."""
    text = text.strip()
    if len(text) <= size:
        return [text] if text else []
    blocks = _split_blocks_preserving_tables(text)
    chunks: list[str] = []
    buf = ""

    def flush_with_overlap(next_seed: str = "") -> str:
        nonlocal buf
        clean = buf.strip()
        if clean:
            chunks.append(clean)
        if overlap > 0 and clean and not clean.lstrip().startswith("|"):
            tail = clean[-overlap:]
            nl = tail.find("\n")
            tail = tail[nl + 1:].strip() if nl >= 0 else tail.strip()
            buf = (tail + "\n\n" + next_seed).strip() + ("\n\n" if next_seed else "")
        else:
            buf = (next_seed + "\n\n") if next_seed else ""
        return buf

    for para in blocks:
        if len(buf) + len(para) + 2 > size and buf.strip():
            flush_with_overlap()
        if len(para) > size:
            if para.lstrip().startswith("|"):
                lines = para.splitlines()
                header = "\n".join(lines[:2]) if len(lines) >= 2 and "---" in lines[1] else ""
                row_buf = header
                for r_line in (lines[2:] if header else lines):
                    if len(row_buf) + len(r_line) + 1 > size and row_buf.strip():
                        chunks.append(row_buf.strip())
                        row_buf = (header + "\n" + r_line) if header else r_line
                    else:
                        row_buf = (row_buf + "\n" + r_line).strip()
                if row_buf.strip():
                    chunks.append(row_buf.strip())
                buf = ""
                continue
            step = max(1, size - max(0, overlap))
            pos = 0
            while pos < len(para):
                piece = para[pos:pos + size].strip()
                if piece:
                    chunks.append(piece)
                if pos + size >= len(para):
                    break
                pos += step
            buf = ""
        else:
            buf += para + "\n\n"
    if buf.strip():
        chunks.append(buf.strip())
    return chunks


EXPAND_CACHE_TTL_S = 3600.0
EXPAND_CACHE_MAX = 256
RRF_TABLE_K = 60


# ======================================================================= 서비스
class QdrantWriter:
    """코어 PR 2: 모든 Qdrant 쓰기 · 삭제를 단일 asyncio.Queue 액터로 직렬화한다 (Windows 로컬 Qdrant 파일 락 방지).
    이벤트 루프가 바뀌면(시험 · 재시작) 새 루프에서 액터를 다시 만든다."""

    def __init__(self) -> None:
        self._queue: Optional[asyncio.Queue] = None
        self._task: Optional[asyncio.Task] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self.max_inflight = 0
        self._inflight = 0
        self.completed = 0

    def _ensure(self) -> asyncio.Queue:
        loop = asyncio.get_running_loop()
        if self._queue is None or self._loop is not loop or self._task is None or self._task.done():
            self._loop = loop
            self._queue = asyncio.Queue()
            self._task = loop.create_task(self._run(self._queue))
        return self._queue

    async def _run(self, queue: asyncio.Queue) -> None:
        while True:
            fn, args, kwargs, fut = await queue.get()
            self._inflight += 1
            self.max_inflight = max(self.max_inflight, self._inflight)
            try:
                res = await asyncio.to_thread(fn, *args, **kwargs)
                if not fut.done():
                    fut.set_result(res)
            except asyncio.CancelledError:  # 서버를 끌 때 색인 중이면 여기서 취소된다. 삼키면 서버가 꺼지지 않는다
                fut.cancel()
                raise
            except BaseException as exc:  # noqa: BLE001
                if not fut.done():
                    fut.set_exception(exc)
            finally:
                self._inflight -= 1
                self.completed += 1
                queue.task_done()

    async def submit(self, fn: Any, *args: Any, **kwargs: Any) -> Any:
        queue = self._ensure()
        fut = asyncio.get_running_loop().create_future()
        await queue.put((fn, args, kwargs, fut))
        return await fut

    def close(self) -> None:
        if self._task is not None and not self._task.done():
            self._task.cancel()
        self._task = None
        self._queue = None


class RagService:
    def __init__(self, settings: Settings, llm: Optional[LLMClientProtocol] = None):
        self.settings = settings
        if llm is None:
            from core.engine import build_llm
            llm = build_llm(settings)
        self.llm = llm
        self.embedder = Embedder(settings)
        self._qdrant: Any = None
        self._writer = QdrantWriter()
        self._catalog: Any = None
        self._fts: Optional[FtsIndex] = None
        # Engine 4.2.0: 검색어 확장 결과 캐시 (같은 질의 반복 시 배경 모델 재호출 생략) — 질의 → (만료 시각, 확장 결과)
        self._expand_cache: dict[str, tuple[float, str]] = {}

    @property
    def catalog(self) -> Any:
        """v0.6: rag_catalog (SQLite) — Qdrant 문서와 1:1 메타 카탈로그."""
        if self._catalog is None:
            from core.ops_store import OpsStore

            self._catalog = OpsStore(self.settings.db_path)
        return self._catalog

    @property
    def fts(self) -> FtsIndex:
        """코어 PR 2: 독립 SQLite FTS5 색인 · 문서 상태 6단계 · 원자적 철회."""
        if self._fts is None:
            self._fts = FtsIndex(self.settings.db_path)
        return self._fts

    # -------------------------------------------------------------- Qdrant
    @property
    def qdrant(self) -> Any:
        if self._qdrant is None:
            from qdrant_client import QdrantClient

            self.settings.qdrant_path.mkdir(parents=True, exist_ok=True)
            self._qdrant = QdrantClient(path=str(self.settings.qdrant_path))
        return self._qdrant

    def close(self) -> None:
        self._writer.close()
        if self._fts is not None:
            self._fts.close()
            self._fts = None
        if self._qdrant is not None:
            self._qdrant.close()
            self._qdrant = None
        if self._catalog is not None:
            self._catalog.close()
            self._catalog = None

    def _ensure_collection(self) -> str:
        from qdrant_client import models

        name = self.embedder.collection
        if not self.qdrant.collection_exists(name):
            self.qdrant.create_collection(
                name, vectors_config=models.VectorParams(size=self.embedder.dim, distance=models.Distance.COSINE))
        else:
            size = self.qdrant.get_collection(name).config.params.vectors.size
            if size != self.embedder.dim:
                raise RuntimeError(
                    f"컬렉션 '{name}' 의 벡터 크기({size})가 EMBEDDING_DIM({self.embedder.dim})과 다릅니다. "
                    ".env 의 RAG_COLLECTION 을 다른 이름으로 바꾸거나 EMBEDDING_DIM 을 맞추세요.")
        return name

    # -------------------------------------------------------------- 파싱
    async def _parse_page(self, page: PageImage, source: str, sem: asyncio.Semaphore) -> tuple[str, dict[str, Any]]:
        if page.image_path is None:  # 이미지가 없으면 추출 텍스트를 그대로 사용 (0토큰)
            return page.text, {}
        try:
            provider, model = self.settings.resolve_vision()
        except RuntimeError:
            return page.text, {}
        prompt = (f"문서: {source} / {page.page_no}페이지\n"
                  f"<page_text>\n{page.text[:6000]}\n</page_text>\n"
                  "위 텍스트는 PDF에서 기계적으로 추출한 참고용이다. 이미지를 기준으로 구조화하라.")
        async with sem:
            try:
                text, usage = await self.llm.generate_vision(provider, model, PARSE_PROMPT, prompt,
                                                             [page.image_path.read_bytes()])
                return str(text), usage
            except Exception as exc:  # noqa: BLE001  한 페이지 실패가 전체를 막지 않도록 텍스트로 대체
                log.warning("%s p%d 멀티모달 파싱 실패, 추출 텍스트로 대체: %s", source, page.page_no, exc)
                return page.text, {}

    # -------------------------------------------------------------- 도구 구현
    def _register_figures(self, project_id: str, doc: Path, pages: list[Any]) -> list[str]:
        """코어 PR 4: 문서에서 추출한 도면을 그림 등록부에 올린다 (원천 = 문서 이름, 판본 = 문서 해시)."""
        figs = [(page.page_no, fp) for page in pages for fp in getattr(page, "figures", [])]
        if not figs:
            return []
        try:
            from core.figure_registry import FigureRegistry, file_sha256

            reg = FigureRegistry(self.settings.db_path)
            rev = file_sha256(doc)
            return [reg.register(project_id, fp, "document_figure", doc.name, source_rev=rev, test_id=Path(fp).stem,
                                 caption=f"{doc.name} {page_no}쪽 도면")["figure_id"] for page_no, fp in figs]
        except Exception:  # noqa: BLE001
            log.warning("문서 도면 그림 등록 실패: %s", doc, exc_info=True)
            return []

    async def ingest_document(self, file_path: str, tier: str, project_id: str, domain: str = "general",
                              approval_status: str = "verified", is_test: Optional[bool] = None) -> dict[str, Any]:
        from qdrant_client import models

        path = Path(file_path)
        if not path.is_absolute():
            path = (PROJECT_ROOT / path).resolve()
        if not path.exists():
            raise FileNotFoundError(f"파일이 없습니다: {path}")
        if tier not in TIERS:
            raise ValueError(f"tier 는 {TIERS} 중 하나여야 합니다.")
        if domain not in DOMAINS:
            domain = "general"
        if approval_status not in ("approved", "verified"):
            approval_status = "verified"
        if tier == "project":
            if not project_id or project_id == GLOBAL:
                raise ValueError("project tier 문서에는 실제 project_id 가 필요합니다.")
        else:
            project_id = GLOBAL

        if is_test is None:  # v0.62: rf-demo.* · 테스트 과제 · RD_AX_ENV=test → 테스트 문서
            is_test = is_test_source(path.name, project_id) or is_test_env()
        suffix = path.suffix.lower()
        stem = safe_name(path.stem)
        proj_ws = self.settings.workspace_dir / safe_name(project_id)
        out_dir = proj_ws / "parsed_pages"
        fig_dir = (proj_ws / "figures") if getattr(self.settings, "rag_extract_figures", True) else None
        method = "pdf"
        if suffix == ".pdf":
            pages = await asyncio.to_thread(pdf_pages, path, out_dir, stem, self.settings.pdf_dpi, fig_dir)
        elif suffix in (".pptx",):
            pages, method = await asyncio.to_thread(pptx_pages, path, out_dir, stem)
        elif suffix in (".md", ".txt"):
            pages, method = [PageImage(1, None, path.read_text(encoding="utf-8", errors="replace"))], "text"
        else:
            raise ValueError(f"지원하지 않는 형식입니다: {suffix} (pdf, pptx, md, txt)")

        figure_ids = await asyncio.to_thread(self._register_figures, project_id, path, pages)
        sem = asyncio.Semaphore(PARSE_CONCURRENCY)
        parsed = await asyncio.gather(*[self._parse_page(p, path.name, sem) for p in pages])

        points_payload: list[dict[str, Any]] = []
        texts: list[str] = []
        all_figures: list[str] = []
        for page, (md, _usage) in zip(pages, parsed):
            fig_paths = [str(fp) for fp in page.figures]
            all_figures.extend(fig_paths)
            for ci, chunk in enumerate(chunk_text(md)):
                payload = {
                    "tier": tier, "project_id": project_id, "domain": domain,
                    "source_file": path.name, "page_no": page.page_no, "chunk_no": ci,
                    "image_path": str(page.image_path) if page.image_path else "",
                    "figure_paths": fig_paths,
                    "approval_status": approval_status, "is_test": bool(is_test), "text": chunk,
                }
                points_payload.append(payload)
                texts.append(f"[{path.name} p.{page.page_no}]\n{chunk}")

        vectors = await self.embedder.embed(texts) if texts else []
        points = [
            models.PointStruct(
                id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"{tier}|{project_id}|{domain}|{path.name}|{p['page_no']}|{p['chunk_no']}")),
                vector=vec, payload=p)
            for p, vec in zip(points_payload, vectors)
        ]
        replace_filter = models.FilterSelector(filter=models.Filter(must=[
            models.FieldCondition(key="project_id", match=models.MatchValue(value=project_id)),
            models.FieldCondition(key="tier", match=models.MatchValue(value=tier)),
            models.FieldCondition(key="domain", match=models.MatchValue(value=domain)),
            models.FieldCondition(key="source_file", match=models.MatchValue(value=path.name)),
        ]))

        def _replace_points() -> None:
            name = self._ensure_collection()
            # 같은 문서를 다시 올리면 기존 청크를 지우고 새로 넣는다
            self.qdrant.delete(name, replace_filter)
            if points:
                self.qdrant.upsert(name, points)

        await self._writer.submit(_replace_points)
        fts_state = await asyncio.to_thread(self._index_fts, path, tier, project_id, domain, bool(is_test),
                                            [(str(pt.id), pl) for pt, pl in zip(points, points_payload)])

        try:  # v0.6: 카탈로그 동기화 (재적재 시 카테고리·격리 상태는 유지하되 격리 문서는 다시 활성화)
            await asyncio.to_thread(self.catalog.upsert_rag_doc, tier=tier, project_id=project_id, domain=domain,
                                    source_file=path.name, chunk_count=len(points), status="active",
                                    is_test=bool(is_test))
        except Exception:  # noqa: BLE001
            log.warning("rag_catalog 갱신 실패", exc_info=True)

        tokens = sum(u.get("input_tokens", 0) + u.get("output_tokens", 0) for _, u in parsed if u)
        first = next((md for md, _ in parsed if md.strip()), "")
        return {
            "source_file": path.name, "tier": tier, "project_id": project_id, "domain": domain,
            "pages": len(pages), "chunks": len(points), "method": method,
            "multimodal_pages": sum(1 for p in pages if p.image_path is not None),
            "extracted_figures": len(all_figures), "figure_paths": all_figures[:10], "figure_ids": figure_ids[:10],
            "embedding": f"{self.embedder.provider}:{self.embedder.model}", "llm_tokens": tokens,
            "summary": first.strip()[:300], "is_test": bool(is_test),
            # 코어 PR 2: 자동 verified 부여 대신 문서 상태 6단계 · 0청크 경고 · 동일 내용 중복 표시
            "source_id": fts_state.get("source_id", ""), "lifecycle": fts_state.get("lifecycle", ""),
            "warnings": fts_state.get("warnings", []), "duplicate_content": fts_state.get("duplicate", False),
        }

    def _index_fts(self, path: Path, tier: str, project_id: str, domain: str, is_test: bool,
                   chunks: list[tuple[str, dict[str, Any]]]) -> dict[str, Any]:
        """FTS5 색인 갱신. 같은 doc(tier · project · domain · 파일명)의 이전 내용은 새 내용으로 바꾸고,
        이름이 같고 내용이 다른 파일은 별도 source 로 보존 기록한다."""
        doc_id = rag_doc_id(tier, project_id, domain, path.name)
        try:
            sha = sha256_file(path)
            src = self.fts.register_source(content_sha256=sha, original_filename=path.name, title=path.stem,
                                           doc_id=doc_id, tier=tier, project_id=project_id, domain=domain,
                                           is_test=is_test)
            # 같은 doc_id 의 이전 버전(내용이 바뀐 재적재)은 Qdrant 에서 교체되었으므로 FTS 에서도 철회한다
            stale = [s["source_id"] for s in self.fts.sources_for_doc(doc_id)
                     if s["source_id"] != src["source_id"] and not s["revoked"]]
            if stale:
                self.fts.revoke(stale, purge=True)
            row = self.fts.index_chunks(src["source_id"], [
                {"chunk_id": cid, "title": path.name, "body": pl.get("text", ""), "page_no": pl.get("page_no", 0),
                 "chunk_no": pl.get("chunk_no", 0), "image_path": pl.get("image_path", "")} for cid, pl in chunks])
            if path.suffix.lower() == ".pdf":
                from core.pdf_anchors import index_pdf
                index_pdf(self.fts, src, path)
            return {**row, "duplicate": bool(src.get("duplicate")),
                    "warnings": list(dict.fromkeys([*row.get("warnings", []), *src.get("warnings", [])]))}
        except Exception:  # noqa: BLE001  색인 실패가 적재 자체를 막지 않게 (검색은 벡터 경로로 동작)
            log.warning("FTS5 색인 갱신 실패", exc_info=True)
            return {"warnings": ["FTS_INDEX_FAILED"]}

    def _revoke_fts_matching(self, source_file: str, tier: Optional[str], project_id: Optional[str]) -> int:
        rows = self.fts._conn.execute(
            "SELECT source_id, tier, project_id FROM rag_sources WHERE original_filename=? AND revoked=0",
            (source_file,)).fetchall()
        ids = [r["source_id"] for r in rows if (not tier or r["tier"] == tier) and
               (not project_id or r["project_id"] == project_id) and r["tier"] != "vault"]
        if ids:
            self.fts.revoke(ids, purge=True)
        return len(ids)

    def _update_fts_chunk(self, chunk_id: str, text: str) -> None:
        from core.fts_index import identifiers_text

        try:
            with self.fts._lock, self.fts._conn:
                self.fts._conn.execute("UPDATE rag_chunks_fts SET body=?, identifiers=? WHERE chunk_id=?",
                                       (text, identifiers_text(text), chunk_id))
        except Exception:  # noqa: BLE001
            log.warning("FTS5 청크 갱신 실패", exc_info=True)

    def _still_visible(self, row: dict[str, Any], viewer: Viewer) -> bool:
        """반환 직전 원자 필터: 이 문서의 FTS source 가 모두 철회 · 격리되었거나 열람 권한이 없으면 뺀다.
        FTS 기록이 없는 종전 문서(legacy_unreviewed)는 Qdrant 필터 결과를 그대로 따른다."""
        sources = self.fts.sources_for_doc(row["doc_id"])
        if not sources:
            return True
        return any(self.fts.visible(s, viewer) for s in sources)

    async def _expand_search_query(self, query: str) -> str:
        """Stage 2 (병목 5 해결): 순수 벡터 검색이 의도를 놓치지 않도록 경량 LLM으로 공학 동의어/영문 약어를 보강한다.
        모의 모드이거나 `rag_llm_assist=False` 또는 호출 실패 시 원문 질의를 그대로 사용한다."""
        q = (query or "").strip()
        if not q or not getattr(self.settings, "rag_llm_assist", True) or self.settings.mock_llm:
            return q
        gen_text = getattr(self.llm, "generate_text", None)
        if gen_text is None:
            return q
        now = time.monotonic()
        hit = self._expand_cache.get(q)
        if hit and hit[0] > now:
            return hit[1]
        try:
            provider, model = self.settings.resolve_background()
            expanded, _ = await gen_text(provider, model, RAG_QUERY_EXPAND_PROMPT, q)
            clean = " ".join(str(expanded or "").splitlines()).strip()
            result = f"{q} {clean[:160]}".strip() if clean else q
        except Exception as exc:  # noqa: BLE001
            log.debug("RAG 검색어 LLM 확장 생략: %s", exc)
            return q  # 실패는 캐시하지 않는다 (일시 장애 뒤 다시 시도)
        if len(self._expand_cache) >= EXPAND_CACHE_MAX:
            for k, _v in sorted(self._expand_cache.items(), key=lambda kv: kv[1][0])[:EXPAND_CACHE_MAX // 4]:
                self._expand_cache.pop(k, None)
        self._expand_cache[q] = (now + EXPAND_CACHE_TTL_S, result)
        return result

    async def search_knowledge(self, query: str, project_id: str, tiers: Optional[list[str]] = None,
                               domain: Optional[str] = None, top_k: int = 5,
                               include_test: Optional[bool] = None,
                               viewer: Optional[Viewer] = None) -> list[dict[str, Any]]:
        """include_test: None 이면 RD_AX_ENV=test 일 때만 테스트 문서 포함 (운영 기본은 제외).
        viewer: 기본은 에이전트(외부 모델 전송 경로) — lead_only · 외부 전송 금지 자료는 들어가지 않는다."""
        viewer = viewer or Viewer.agent()
        from qdrant_client import models

        if include_test is None:
            include_test = is_test_env()
        tiers = [t for t in (tiers or list(TIERS)) if t in TIERS]
        if not tiers or not query.strip():
            return []
        name = self.embedder.collection
        if not await asyncio.to_thread(self.qdrant.collection_exists, name):
            return []

        should: list[Any] = []
        if "project" in tiers and project_id and project_id != GLOBAL:
            # 보안 격리: project tier 는 반드시 같은 project_id 만
            should.append(models.Filter(must=[
                models.FieldCondition(key="tier", match=models.MatchValue(value="project")),
                models.FieldCondition(key="project_id", match=models.MatchValue(value=project_id)),
            ]))
        shared = [t for t in tiers if t != "project"]
        if shared:
            should.append(models.Filter(must=[
                models.FieldCondition(key="tier", match=models.MatchAny(any=shared)),
                models.FieldCondition(key="project_id", match=models.MatchValue(value=GLOBAL)),
            ]))
        if not should:
            return []
        must: list[Any] = [models.FieldCondition(key="approval_status", match=models.MatchAny(any=["approved", "verified"]))]
        if domain:
            must.append(models.FieldCondition(key="domain", match=models.MatchValue(value=domain)))
        must_not: list[Any] = []
        test_docs: set[str] = set()
        if not include_test:  # v0.62: 테스트/목업 문서 제외 (페이로드 + 카탈로그 이중 확인)
            must_not.append(models.FieldCondition(key="is_test", match=models.MatchValue(value=True)))
            try:
                test_docs = await asyncio.to_thread(self.catalog.test_doc_ids)
            except Exception:  # noqa: BLE001
                log.debug("테스트 문서 목록 조회 실패", exc_info=True)

        limit = max(1, min(top_k, 20))
        expanded_query = await self._expand_search_query(query)
        vec = (await self.embedder.embed([expanded_query], query=True))[0]
        candidate_pool = max(limit * 3, limit + 10) + (10 if test_docs else 0)
        res = await asyncio.to_thread(
            self.qdrant.query_points, name, query=vec, limit=candidate_pool,
            query_filter=models.Filter(must=must, should=should, must_not=must_not or None), with_payload=True,
        )
        rows: list[dict[str, Any]] = []
        for pt in res.points:
            p = pt.payload or {}
            doc_id = rag_doc_id(p.get("tier", ""), p.get("project_id", ""), p.get("domain", ""), p.get("source_file", ""))
            if not include_test and (doc_id in test_docs or is_test_source(p.get("source_file", ""), "")):
                continue
            rows.append({**self._row(str(pt.id), str(p.get("text", "")), p, doc_id, float(pt.score), expanded_query),
                         "_vec": True})
        # 코어 PR 2 · Path 1: 벡터 후보와 별개로 독립 FTS5 에서 직접 후보를 찾는다 (같은 보안 · 테스트 필터 적용)
        by_key = {r["_key"]: r for r in rows}
        fts_keys: list[str] = []
        shared_tiers = {t for t in tiers if t != "project"}

        def accept(c: dict[str, Any]) -> bool:
            if c["tier"] == "project":
                ok = "project" in tiers and bool(project_id) and project_id != GLOBAL and c["project_id"] == project_id
            else:
                ok = c["tier"] in shared_tiers and c["project_id"] == GLOBAL
            if domain and c["domain"] != domain:
                ok = False
            if not include_test and (c["is_test"] or c["doc_id"] in test_docs
                                     or is_test_source(c["original_filename"], "")):
                ok = False
            return ok

        try:
            fts_hits = await asyncio.to_thread(self.fts.search, query, viewer=viewer, limit=candidate_pool,
                                               accept=accept)
        except Exception:  # noqa: BLE001
            log.debug("FTS5 검색 생략", exc_info=True)
            fts_hits = []
        for h in fts_hits:
            key = h["chunk_id"]
            fts_keys.append(key)
            if key not in by_key:
                payload = {"source_file": h["original_filename"], "page_no": h.get("page_no") or 0,
                           "image_path": h.get("image_path") or "", "figure_paths": [], "tier": h["tier"],
                           "domain": h["domain"], "is_test": h["is_test"]}
                row = self._row(key, h["body"], payload, h["doc_id"], 0.0, expanded_query)
                by_key[key] = row
                rows.append(row)
            by_key[key]["authority"] = h.get("authority", "unreviewed")
        # 반환 직전 원자 필터 (철회 · 격리 · 공개 범위 · 외부 전송 허용)
        rows = [r for r in rows if await asyncio.to_thread(self._still_visible, r, viewer)]
        # 경로별 순위: 벡터(dense) · FTS5 · 정확 품번 · (보조) 음절 2-gram BM25
        bm25 = bm25_scores(expanded_query, [r["_lex_text"] for r in rows])
        keys = [r["_key"] for r in rows]
        dense = [keys[i] for i in sorted(range(len(rows)), key=lambda i: (-rows[i]["vector_score"], i))
                 if rows[i].get("_vec")]
        lex = [keys[i] for i in sorted(range(len(rows)), key=lambda i: (-bm25[i], i)) if bm25[i] > 0]
        alive = set(keys)
        fts_rank = [k for k in fts_keys if k in alive]
        exact = [k for k in (fts_rank + dense) if by_key[k]["part_match_level"] == "exact"]
        exact = list(dict.fromkeys(exact))
        auth = {r["_key"]: authority_weight(r.get("authority", "unreviewed"), r["part_match_level"]) for r in rows}
        fused = authority_rrf({"dense": dense, "fts5": fts_rank, "exact_id": exact}, auth, extra=[(lex, 1.0)])
        for r in rows:
            # 표 포함 청크는 순위 반 칸 정도의 소폭 가산 (동점 해소 수준)
            bonus = 0.5 / (RRF_TABLE_K + 1) if r.pop("_table") else 0.0
            r["rrf_score"] = round(fused.get(r["_key"], 0.0) + bonus * auth.get(r["_key"], 0.7), 6)
            r["paths"] = [n for n, lst in (("dense", dense), ("fts5", fts_rank), ("exact_id", exact), ("bigram", lex))
                          if r["_key"] in lst]
            r.pop("_lex_text", None)
        order = sorted(range(len(rows)), key=lambda i: (-rows[i]["rrf_score"], -rows[i]["vector_score"], i))
        # 문서당 2청크까지 먼저 채우고 남는 자리는 나머지로 채운다 (결과 개수는 종전과 같음)
        picked = diverse_top([rows[i] for i in order], limit, lambda r: r["doc_id"], per_group=2)
        out = []
        hits: set[str] = set()
        for row in picked:
            row.pop("_key", None)
            row.pop("_vec", None)
            from core.pdf_anchors import enabled as anchors_enabled
            if anchors_enabled() and str(row.get("source_file", "")).lower().endswith(".pdf"):
                src = self.fts.pdf_source(row["doc_id"], viewer, project_id)
                if src:
                    page = self.fts.pdf_page(src["source_id"], row["page_no"])
                    row["anchor_ids"] = [a["anchor_id"] for a in page if a["text"] and a["text"] in row["text"]][:24]
            hits.add(row["doc_id"])
            out.append(row)
        try:  # v0.6: 검색 히트 수 (RAG 맵에서 자주 쓰이는 문서 확인)
            await asyncio.to_thread(self.catalog.add_rag_hits, hits)
        except Exception:  # noqa: BLE001
            log.debug("히트 수 기록 실패", exc_info=True)
        return out

    @staticmethod
    def _row(key: str, body_text: str, p: dict[str, Any], doc_id: str, vec_score: float,
             expanded_query: str) -> dict[str, Any]:
        lex_text = f"{p.get('source_file', '')}\n{body_text}"
        lex_score = query_coverage(expanded_query, lex_text)
        table_bonus = 0.03 if "|---" in body_text else 0.0
        level, warns = part_match_level(expanded_query, body_text)
        # score 는 종전과 같은 척도(벡터 80% + 어휘 일치 20% + 표 가산)로 유지해 화면 · 프롬프트 표시를 바꾸지 않는다
        return {
            "text": body_text, "source_file": p.get("source_file", ""), "page_no": p.get("page_no", 0),
            "score": round(vec_score * 0.8 + lex_score * 0.2 + table_bonus, 4), "vector_score": round(vec_score, 4),
            "lexical_score": round(lex_score, 4), "image_path": p.get("image_path", ""),
            "figure_paths": list(p.get("figure_paths") or []), "tier": p.get("tier", ""), "domain": p.get("domain", ""),
            "doc_id": doc_id, "is_test": bool(p.get("is_test")), "part_match_level": level, "warnings": warns,
            "authority": "unreviewed", "_key": key, "_lex_text": lex_text, "_table": table_bonus > 0,
        }

    # ------------------------------------------------------------ v0.4: 문서 관리 (대시보드)
    async def list_documents(self) -> list[dict[str, Any]]:
        """적재된 문서를 (tier, project_id, domain, source_file) 단위로 묶어 반환한다."""
        name = self.embedder.collection
        if not await asyncio.to_thread(self.qdrant.collection_exists, name):
            return []
        docs: dict[tuple[str, str, str, str], dict[str, Any]] = {}
        offset = None
        while True:
            points, offset = await asyncio.to_thread(
                self.qdrant.scroll, name, limit=512, offset=offset, with_payload=True, with_vectors=False)
            for pt in points:
                p = pt.payload or {}
                key = (p.get("tier", ""), p.get("project_id", ""), p.get("domain", ""), p.get("source_file", ""))
                d = docs.setdefault(key, {"tier": key[0], "project_id": key[1], "domain": key[2],
                                          "source_file": key[3], "chunks": 0, "pages": set(),
                                          "approval_status": p.get("approval_status", ""),
                                          "is_test": bool(p.get("is_test")) or is_test_source(key[3], key[1]),
                                          "doc_id": rag_doc_id(*key)})
                d["chunks"] += 1
                d["pages"].add(p.get("page_no", 0))
            if offset is None:
                break
        out = []
        for d in docs.values():
            d["pages"] = len(d["pages"])
            try:  # 코어 PR 2: 검토 이력 없는 종전 verified 는 legacy_unreviewed 로 표시
                d["lifecycle"] = await asyncio.to_thread(self.fts.lifecycle_of_doc, d["doc_id"],
                                                         d.get("approval_status", ""))
            except Exception:  # noqa: BLE001
                d["lifecycle"] = "legacy_unreviewed"
            out.append(d)
        return sorted(out, key=lambda d: (TIERS.index(d["tier"]) if d["tier"] in TIERS else 9, d["source_file"]))

    async def delete_document(self, source_file: str, tier: Optional[str] = None,
                              project_id: Optional[str] = None) -> dict[str, Any]:
        from qdrant_client import models

        if not source_file:
            raise ValueError("source_file 이 필요합니다.")
        name = self.embedder.collection
        if not await asyncio.to_thread(self.qdrant.collection_exists, name):
            return {"source_file": source_file, "deleted_chunks": 0}
        must: list[Any] = [models.FieldCondition(key="source_file", match=models.MatchValue(value=source_file))]
        if tier:
            must.append(models.FieldCondition(key="tier", match=models.MatchValue(value=tier)))
        if project_id:
            must.append(models.FieldCondition(key="project_id", match=models.MatchValue(value=project_id)))
        flt = models.Filter(must=must)
        def _count_delete() -> int:
            n = self.qdrant.count(name, count_filter=flt, exact=True).count
            self.qdrant.delete(name, models.FilterSelector(filter=flt))
            return n

        await asyncio.to_thread(self._revoke_fts_matching, source_file, tier, project_id)  # 검색 차단을 먼저
        count = await self._writer.submit(_count_delete)
        try:
            await asyncio.to_thread(self.catalog.delete_rag_docs_matching, source_file, tier, project_id)
        except Exception:  # noqa: BLE001
            log.warning("rag_catalog 삭제 실패", exc_info=True)
        return {"source_file": source_file, "tier": tier or "", "project_id": project_id or "", "deleted_chunks": count}

    # ------------------------------------------------------------ v0.6: RAG 정화 (v0.61 부터 이 서버가 직접 제공 / 관리자 모드)
    async def sync_catalog(self) -> dict[str, Any]:
        """Qdrant 실제 내용 기준으로 rag_catalog 를 맞춘다 (v0.5 이전에 적재한 문서도 카탈로그에 등록)."""
        docs = await self.list_documents()
        seen = set()
        for d in docs:
            seen.add(d["doc_id"])
            cur = await asyncio.to_thread(self.catalog.get_rag_doc, d["doc_id"])
            status = "quarantined" if d.get("approval_status") == "quarantined" else "active"
            is_test = bool(d.get("is_test")) or bool(cur and cur.get("is_test"))
            if (cur is None or cur["chunk_count"] != d["chunks"] or cur["status"] != status
                    or bool(cur.get("is_test")) != is_test):
                await asyncio.to_thread(self.catalog.upsert_rag_doc, tier=d["tier"], project_id=d["project_id"],
                                        domain=d["domain"], source_file=d["source_file"], chunk_count=d["chunks"],
                                        status=status, is_test=is_test)
        removed = 0
        with derived("지식창고의 실제 내용에 맞춤"):
            for row in await asyncio.to_thread(self.catalog.list_rag_docs):
                if row["doc_id"] not in seen:
                    await asyncio.to_thread(self.catalog.delete_rag_doc, row["doc_id"])
                    removed += 1
        return {"documents": len(docs), "removed_stale": removed}

    async def apply_test_flags(self) -> dict[str, Any]:
        """v0.62: Qdrant 페이로드의 is_test 를 카탈로그(rag_catalog.is_test)·rf-demo.* 규칙과 맞춘다.
        migrate_v062.py 가 한 번 부르고, 이후에는 적재 시점에 바로 기록된다."""
        from qdrant_client import models

        name = self.embedder.collection
        if not await asyncio.to_thread(self.qdrant.collection_exists, name):
            return {"documents": 0, "marked_test": 0, "updated": 0}
        docs = await self.list_documents()
        updated = marked = 0
        for d in docs:
            cur = await asyncio.to_thread(self.catalog.get_rag_doc, d["doc_id"])
            want = bool(cur and cur.get("is_test")) or is_test_source(d["source_file"], d["project_id"])
            marked += int(want)
            flt = self._doc_filter(d)
            want_cnt = (await asyncio.to_thread(
                self.qdrant.count, name, exact=True, count_filter=models.Filter(
                    must=flt.must, must_not=[models.FieldCondition(key="is_test",
                                                                   match=models.MatchValue(value=want))]))).count
            if want_cnt:  # 아직 값이 다르거나 없는 청크가 있으면 갱신
                await self._writer.submit(self.qdrant.set_payload, name, payload={"is_test": want},
                                          points=models.FilterSelector(filter=flt))
                updated += 1
            if cur is not None and bool(cur.get("is_test")) != want:
                await asyncio.to_thread(self.catalog.set_rag_test_flag, d["doc_id"], want)
        return {"documents": len(docs), "marked_test": marked, "updated": updated}

    async def category_stats(self, sync: bool = True, include_test: bool = True) -> dict[str, Any]:
        """v0.61: 옛 rd_rag_admin.get_rag_category_stats 를 이 서버로 통합."""
        from core.rag_admin import TIER_LABELS

        synced: Any = None
        if sync:
            try:
                synced = await self.sync_catalog()
            except Exception as exc:  # noqa: BLE001
                synced = {"error": str(exc)}
        stats = await asyncio.to_thread(self.catalog.rag_stats, include_test)
        stats["sync"] = synced
        stats["tier_labels"] = TIER_LABELS
        return stats

    async def _doc(self, doc_id: str) -> dict[str, Any]:
        row = await asyncio.to_thread(self.catalog.get_rag_doc, doc_id)
        if row is None:
            await self.sync_catalog()
            row = await asyncio.to_thread(self.catalog.get_rag_doc, doc_id)
        if row is None:
            raise ValueError(f"문서를 찾을 수 없습니다: {doc_id}")
        return row

    @staticmethod
    def _doc_filter(row: dict[str, Any]) -> Any:
        from qdrant_client import models

        return models.Filter(must=[
            models.FieldCondition(key=k, match=models.MatchValue(value=row[k]))
            for k in ("tier", "project_id", "domain", "source_file")
        ])

    async def inspect_document_chunks(self, doc_id: str) -> list[dict[str, Any]]:
        row = await self._doc(doc_id)
        name = self.embedder.collection
        if not await asyncio.to_thread(self.qdrant.collection_exists, name):
            return []
        out: list[dict[str, Any]] = []
        offset = None
        while True:
            points, offset = await asyncio.to_thread(
                self.qdrant.scroll, name, scroll_filter=self._doc_filter(row), limit=256, offset=offset,
                with_payload=True, with_vectors=False)
            for pt in points:
                p = pt.payload or {}
                out.append({"chunk_id": str(pt.id), "page_no": p.get("page_no", 0), "chunk_no": p.get("chunk_no", 0),
                            "text": p.get("text", ""), "image_path": p.get("image_path", ""),
                            "approval_status": p.get("approval_status", ""), "edited": bool(p.get("edited")),
                            "edited_at": p.get("edited_at", ""), "source_file": p.get("source_file", ""),
                            "tier": p.get("tier", ""), "domain": p.get("domain", ""),
                            "project_id": p.get("project_id", "")})
            if offset is None:
                break
        return sorted(out, key=lambda c: (c["page_no"], c["chunk_no"]))

    async def update_chunk_text(self, doc_id: str, chunk_id: str, corrected_text: str) -> dict[str, Any]:
        """청크 하나의 텍스트를 고치고 그 청크만 다시 임베딩해 Upsert."""
        from datetime import datetime, timezone

        from qdrant_client import models

        text = (corrected_text or "").strip()
        if not text:
            raise ValueError("수정할 텍스트가 비어 있습니다.")
        row = await self._doc(doc_id)
        name = self.embedder.collection
        found = await asyncio.to_thread(self.qdrant.retrieve, name, ids=[chunk_id], with_payload=True)
        if not found:
            raise ValueError(f"청크를 찾을 수 없습니다: {chunk_id}")
        payload = dict(found[0].payload or {})
        if any(payload.get(k) != row[k] for k in ("tier", "project_id", "domain", "source_file")):
            raise ValueError("이 청크는 해당 문서에 속하지 않습니다.")
        before = payload.get("text", "")
        payload.update(text=text, edited=True, edited_at=datetime.now(timezone.utc).isoformat())
        vec = (await self.embedder.embed([f"[{payload.get('source_file', '')} p.{payload.get('page_no', 0)}]\n{text}"]))[0]
        await self._writer.submit(self.qdrant.upsert, name,
                                  [models.PointStruct(id=found[0].id, vector=vec, payload=payload)])
        await asyncio.to_thread(self._update_fts_chunk, str(found[0].id), text)
        await asyncio.to_thread(self.catalog.upsert_rag_doc, tier=row["tier"], project_id=row["project_id"],
                                domain=row["domain"], source_file=row["source_file"], chunk_count=row["chunk_count"])
        await asyncio.to_thread(self.catalog.record_rag_edit, doc_id, before, text)
        return {"doc_id": doc_id, "chunk_id": chunk_id, "before": before, "after": text, "reembedded": True,
                "embedding": f"{self.embedder.provider}:{self.embedder.model}"}

    async def set_document_status(self, doc_id: str, action: str) -> dict[str, Any]:
        """quarantine: 검색 제외 / restore: 되살리기 / delete_permanent: 벡터·카탈로그·적재 기록 영구 삭제."""
        from qdrant_client import models

        if action not in ("quarantine", "restore", "delete_permanent"):
            raise ValueError("action 은 quarantine | restore | delete_permanent 중 하나입니다.")
        row = await self._doc(doc_id)
        name = self.embedder.collection
        flt = self._doc_filter(row)
        exists = await asyncio.to_thread(self.qdrant.collection_exists, name)
        if action == "delete_permanent":
            count = 0
            await asyncio.to_thread(self.fts.revoke_doc, doc_id)  # 검색 차단을 먼저 (게이트 → DB)
            if exists:
                def _count_delete() -> int:
                    n = self.qdrant.count(name, count_filter=flt, exact=True).count
                    self.qdrant.delete(name, models.FilterSelector(filter=flt))
                    return n

                count = await self._writer.submit(_count_delete)
            await asyncio.to_thread(self.catalog.delete_rag_doc, doc_id)
            manifest_removed = await asyncio.to_thread(self._remove_from_manifest, row)
            return {"doc_id": doc_id, "action": action, "deleted_chunks": count,
                    "manifest_removed": manifest_removed, "source_file": row["source_file"]}
        if not exists:
            raise ValueError("지식창고 컬렉션이 없습니다.")
        points, _ = await asyncio.to_thread(self.qdrant.scroll, name, scroll_filter=flt, limit=1, with_payload=True,
                                            with_vectors=False)
        current = (points[0].payload or {}) if points else {}
        if action == "quarantine":
            old = current.get("approval_status", "verified")
            payload = {"approval_status": "quarantined",
                       "orig_approval_status": old if old != "quarantined" else current.get("orig_approval_status", "verified")}
            status = "quarantined"
        else:
            payload = {"approval_status": current.get("orig_approval_status") or "verified"}
            status = "active"
        if status == "quarantined":  # 격리는 검색 차단을 먼저
            await asyncio.to_thread(self.fts.set_state_for_doc, doc_id, "quarantined")
        await self._writer.submit(self.qdrant.set_payload, name, payload=payload,
                                  points=models.FilterSelector(filter=flt))
        if status == "active":
            await asyncio.to_thread(self.fts.set_state_for_doc, doc_id, "active")
        await asyncio.to_thread(self.catalog.set_rag_status, doc_id, status)
        return {"doc_id": doc_id, "action": action, "status": status, "source_file": row["source_file"]}

    def _remove_from_manifest(self, row: dict[str, Any]) -> int:
        """scripts/ingest_company_kb.py 의 data/ingest_manifest.json 에서 같은 파일 기록을 지운다 (다시 적재 가능)."""
        import json

        path = self.settings.data_dir / "ingest_manifest.json"
        if not path.exists():
            return 0
        try:
            manifest = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return 0
        keys = [k for k, v in manifest.items()
                if k.rsplit("/", 1)[-1] == row["source_file"] and (not isinstance(v, dict) or
                                                                     (v.get("tier", row["tier"]) == row["tier"] and
                                                                      v.get("domain", row["domain"]) == row["domain"]))]
        for k in keys:
            manifest.pop(k, None)
        if keys:
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(path)
        return len(keys)


# ======================================================================= MCP 서버
_service: Optional[RagService] = None


def get_service() -> RagService:
    global _service
    if _service is None:
        settings = load_settings()
        settings.ensure_dirs()
        _service = RagService(settings)
    return _service


def set_service(service: Optional[RagService]) -> None:
    """테스트/인프로세스용 서비스 주입."""
    global _service
    _service = service


def build_server() -> Any:
    from fastmcp import FastMCP

    mcp = FastMCP("rd-ax-rag")

    @mcp.tool
    async def ingest_document(file_path: str, tier: str, project_id: str, domain: str = "general") -> dict:
        """PDF/PPTX 문서를 페이지 이미지 기반으로 멀티모달 파싱해 지식창고(Qdrant)에 등록한다.
        tier: company | project | domain. company/domain 은 project_id 가 GLOBAL 로 저장된다."""
        return await get_service().ingest_document(file_path, tier, project_id, domain)

    # v0.62: 조회형 도구는 모두 JSON Envelope {"ok","count","items","filters","message"} 로 돌려준다.
    #        0건이어도 빈 문자열이 아니라 {"ok": true, "count": 0, "items": []} 이고, 실패면 ok=false + error_code.
    @mcp.tool
    async def search_knowledge(query: str, project_id: str, tiers: list[str] | None = None,
                               domain: str | None = None, top_k: int = 5, include_test: bool = False) -> dict:
        """3-Tier 지식창고 검색. project tier 는 같은 project_id 문서만 반환한다.
        include_test=false(기본)면 테스트/목업 문서(rf-demo.* 등)는 제외한다.
        반환: {"ok", "count", "items": [{text, source_file, page_no, score, tier, domain, doc_id}], "filters", "message"}"""
        filters = {"project_id": project_id, "tiers": tiers or ["company", "project", "domain"], "domain": domain or "",
                   "top_k": top_k, "include_test": include_test}
        return await guarded("RAG_SEARCH_FAILED", filters, lambda: get_service().search_knowledge(
            query, project_id, tiers, domain, top_k, include_test=include_test or is_test_env()))

    @mcp.tool
    async def list_documents(include_test: bool = False) -> dict:
        """지식창고에 적재된 문서 목록 (tier / project_id / domain / source_file / chunks / pages). Envelope 로 반환."""
        async def run() -> list[dict]:
            docs = await get_service().list_documents()
            return docs if include_test or is_test_env() else [d for d in docs if not d.get("is_test")]

        return await guarded("RAG_LIST_FAILED", {"include_test": include_test}, run)

    @mcp.tool
    async def delete_document(source_file: str, tier: str | None = None, project_id: str | None = None) -> dict:
        """지식창고에서 문서를 삭제한다. tier / project_id 를 주면 그 범위만 삭제."""
        return await get_service().delete_document(source_file, tier, project_id)

    # ---- v0.6 → v0.61: RAG 정화 도구 통합 (옛 rd_rag_admin 8007 서버는 없앰. Qdrant 폴더는 이 서버만 연다)
    @mcp.tool
    async def get_rag_category_stats(include_test: bool = False) -> dict:
        """RAG 카탈로그를 Qdrant 와 동기화한 뒤 tier × category 별 문서 수 · 청크 수 · 격리 수 · 검색 히트 수를 돌려준다.
        include_test=false(기본)면 테스트/목업 문서는 집계에서 뺀다."""
        return await get_service().category_stats(include_test=include_test or is_test_env())

    @mcp.tool
    async def list_rag_documents(tier: str = "", category: str = "", status: str = "",
                                 include_test: bool = False) -> dict:
        """카탈로그 문서 목록 (Envelope). tier: company|project|domain, category: test_report|paper|patent|datasheet|
        ppt|meeting|spec|other, status: active|quarantined (비우면 전체). include_test=false 면 테스트 문서 제외."""
        svc = get_service()
        filters = {"tier": tier, "category": category, "status": status, "include_test": include_test}
        return await guarded("RAG_CATALOG_FAILED", filters, lambda: asyncio.to_thread(
            svc.catalog.list_rag_docs, tier=tier or None, category=category or None, status=status or None,
            include_test=include_test or is_test_env()))

    @mcp.tool
    async def quarantine_or_delete_document(doc_id: str, action: str) -> dict:
        """quarantine: AI 검색(search_knowledge)에서 즉시 제외 / restore: 되살리기 /
        delete_permanent: Qdrant 벡터 + rag_catalog + ingest_manifest.json 기록을 영구 삭제."""
        return await get_service().set_document_status(doc_id, action)

    @mcp.tool
    async def set_document_category(doc_id: str, category: str) -> dict:
        """문서 카테고리 수동 지정: test_report | paper | patent | datasheet | ppt | meeting | spec | other."""
        row = await asyncio.to_thread(get_service().catalog.set_rag_category, doc_id, category)
        if row is None:
            raise ValueError(f"문서를 찾을 수 없습니다: {doc_id}")
        return row

    @mcp.tool
    async def sync_rag_catalog() -> dict:
        """Qdrant 실제 내용 기준으로 rag_catalog(SQLite) 를 동기화한다."""
        return await get_service().sync_catalog()

    @mcp.tool
    async def inspect_document_chunks(doc_id: str) -> dict:
        """문서(doc_id)의 모든 청크 원문 · 페이지 번호 · 메타데이터 (Envelope)."""
        return await guarded("RAG_INSPECT_FAILED", {"doc_id": doc_id},
                             lambda: get_service().inspect_document_chunks(doc_id))

    @mcp.tool
    async def apply_test_flags() -> dict:
        """v0.62: Qdrant 청크 페이로드의 is_test 를 rag_catalog · rf-demo.* 규칙과 맞춘다 (migrate_v062.py 가 호출)."""
        return await get_service().apply_test_flags()

    @mcp.tool
    async def update_chunk_text(doc_id: str, chunk_id: str, corrected_text: str) -> dict:
        """청크 텍스트를 고치고 그 청크만 다시 임베딩해 저장한다."""
        return await get_service().update_chunk_text(doc_id, chunk_id, corrected_text)

    @mcp.tool
    async def set_document_status(doc_id: str, action: str) -> dict:
        """action: quarantine(검색 제외) | restore(되살리기) | delete_permanent(영구 삭제)."""
        return await get_service().set_document_status(doc_id, action)

    return mcp


mcp = build_server()


if __name__ == "__main__":
    # stdio (기본) 또는 --http --port 8001 (v0.4 HTTP 상주 모드)
    from mcp_servers.http_runner import serve

    serve(mcp, default_port=8001)
