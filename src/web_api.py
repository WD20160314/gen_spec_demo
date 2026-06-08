"""Web API layer wrapping gen_spec_demo core logic.

All intermediate state is persisted to disk so it survives Streamlit reruns.
"""
import concurrent.futures
import json
import logging
import os
import threading
import time
from pathlib import Path
from typing import Optional

from src.pdf import extract_full_text, extract_toc, identify_chapters, split_by_chapter
from src.generator import generate_chapter, generate_index
from src.config.settings import settings

logger = logging.getLogger(__name__)

BASE_DIR = os.path.abspath(settings.default_output_dir)
UPLOAD_DIR = os.path.join(BASE_DIR, "uploads")
WORK_DIR = os.path.join(BASE_DIR, "work")
os.makedirs(UPLOAD_DIR, exist_ok=True)
os.makedirs(WORK_DIR, exist_ok=True)


def _extracted_text_path() -> str:
    return os.path.join(WORK_DIR, "extracted_text.txt")


def _chapters_json_path() -> str:
    return os.path.join(WORK_DIR, "chapters.json")


def _meta_json_path() -> str:
    return os.path.join(WORK_DIR, "meta.json")


class GenSpecAPI:
    """API class for the spec-to-HTML generation pipeline.

    State is persisted to disk in WORK_DIR, so it survives Streamlit's
    rerun-triggered re-instantiation.
    """

    def __init__(self):
        self._extracted_text: Optional[str] = None
        self._toc_entries: list[dict] = []
        self._chapters: list[dict] = []
        self._chapter_texts: dict[str, str] = {}
        self._spec_name: str = "Technical Specification"
        self._uploaded_pdf: Optional[str] = None
        self._output_dir: Optional[str] = None

        # Reload persisted state from disk
        self._load_state()

    # ============ Disk persistence ============

    def save_extract_result(self, result: dict):
        """Persist extraction result summary alongside text."""
        meta_path = _meta_json_path()
        meta = {}
        if os.path.exists(meta_path):
            try:
                with open(meta_path, "r", encoding="utf-8") as f:
                    meta = json.load(f)
            except Exception:
                pass
        meta["extract_result"] = result
        with open(meta_path, "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False)

    def get_extract_result(self) -> dict | None:
        """Retrieve persisted extraction result."""
        meta_path = _meta_json_path()
        if os.path.exists(meta_path):
            try:
                with open(meta_path, "r", encoding="utf-8") as f:
                    meta = json.load(f)
                return meta.get("extract_result")
            except Exception:
                pass
        return None

    def save_toc_result(self, result: dict):
        """Persist TOC result summary."""
        meta_path = _meta_json_path()
        meta = {}
        if os.path.exists(meta_path):
            try:
                with open(meta_path, "r", encoding="utf-8") as f:
                    meta = json.load(f)
            except Exception:
                pass
        meta["toc_result"] = result
        with open(meta_path, "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False)

    def get_toc_result(self) -> dict | None:
        """Retrieve persisted TOC result."""
        meta_path = _meta_json_path()
        if os.path.exists(meta_path):
            try:
                with open(meta_path, "r", encoding="utf-8") as f:
                    meta = json.load(f)
                return meta.get("toc_result")
            except Exception:
                pass
        return None

    def _save_state(self):
        """Persist current state to disk."""
        meta_path = _meta_json_path()
        meta = {}
        if os.path.exists(meta_path):
            try:
                with open(meta_path, "r", encoding="utf-8") as f:
                    meta = json.load(f)
            except Exception:
                pass
        meta["spec_name"] = self._spec_name
        meta["uploaded_pdf"] = self._uploaded_pdf
        meta["output_dir"] = self._output_dir
        with open(meta_path, "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False)

        if self._extracted_text:
            with open(_extracted_text_path(), "w", encoding="utf-8") as f:
                f.write(self._extracted_text)

        if self._chapters:
            with open(_chapters_json_path(), "w", encoding="utf-8") as f:
                json.dump(self._chapters, f, ensure_ascii=False, indent=2)

    def _load_state(self):
        """Reload persisted state from disk."""
        meta_path = _meta_json_path()
        if os.path.exists(meta_path):
            try:
                with open(meta_path, "r", encoding="utf-8") as f:
                    meta = json.load(f)
                self._spec_name = meta.get("spec_name", self._spec_name)
                self._uploaded_pdf = meta.get("uploaded_pdf")
                self._output_dir = meta.get("output_dir")
            except Exception:
                pass

        txt_path = _extracted_text_path()
        if os.path.exists(txt_path):
            try:
                self._extracted_text = Path(txt_path).read_text(encoding="utf-8")
            except Exception:
                pass

        chapters_path = _chapters_json_path()
        if os.path.exists(chapters_path):
            try:
                self._chapters = json.loads(Path(chapters_path).read_text(encoding="utf-8"))
            except Exception:
                pass

    # ============ Helpers ============

    @property
    def has_extracted_text(self) -> bool:
        return bool(self._extracted_text)

    @property
    def has_chapters(self) -> bool:
        return len(self._chapters) > 0

    @property
    def chapter_count(self) -> int:
        return len(self._chapters)

    @property
    def spec_name(self) -> str:
        return self._spec_name

    @property
    def output_dir(self) -> Optional[str]:
        return self._output_dir

    def get_chapters(self) -> list[dict]:
        return list(self._chapters)

    # ---------- Step 1: Upload & Extract ----------

    def upload_and_extract(self, uploaded_file, progress_callback=None) -> dict:
        """Upload a PDF, save it, and extract full text."""
        filepath = os.path.join(UPLOAD_DIR, uploaded_file.name)
        file_size_mb = len(uploaded_file.getbuffer()) / (1024 * 1024)
        # Estimate: ~100 KB/s for pdfplumber, so ~10s per MB minimum
        est_sec = max(10, file_size_mb * 10)

        with open(filepath, "wb") as f:
            f.write(uploaded_file.getbuffer())

        self._uploaded_pdf = filepath

        if progress_callback:
            progress_callback(0.0, f"正在提取 PDF 文本... (文件 {file_size_mb:.0f} MB, 预计 {est_sec:.0f}s)")

        t0 = time.time()

        # Inner callback bridges pdfplumber page progress → 0.0-0.95 range
        def _page_progress(pct, page, total):
            if progress_callback:
                scaled = pct * 0.95  # map to 0.0-0.95
                progress_callback(scaled, f"正在提取第 {page}/{total} 页... (文件 {file_size_mb:.0f} MB)")

        self._extracted_text = extract_full_text(filepath, progress_callback=_page_progress)
        elapsed = time.time() - t0

        if progress_callback:
            progress_callback(0.96, "正在识别规范名称...")

        self._spec_name = self._detect_spec_name()
        page_count = self._extracted_text.count("=== PAGE ")

        self._save_state()

        result = {
            "filename": uploaded_file.name,
            "pages": page_count,
            "chars": len(self._extracted_text),
            "spec_name": self._spec_name,
            "elapsed_sec": round(elapsed, 1),
        }
        self.save_extract_result(result)

        if progress_callback:
            progress_callback(1.0, f"提取完成: {page_count} 页, {len(self._extracted_text):,} 字符 ({elapsed:.1f}s)")

        return result

    # ---------- Step 2: Parse TOC ----------

    def parse_toc(self, progress_callback=None) -> dict:
        """Parse table of contents and identify chapters."""
        if not self._extracted_text:
            return {"error": "未提取文本。请先上传并提取 PDF。"}

        if progress_callback:
            progress_callback(0.1, "正在扫描目录条目...")

        t0 = time.time()
        self._toc_entries = extract_toc(self._extracted_text, max_pages=35)

        if progress_callback:
            progress_callback(0.5, f"找到 {len(self._toc_entries)} 个 TOC 条目，正在识别章节...")

        self._chapters = identify_chapters(self._toc_entries)
        elapsed = time.time() - t0

        self._save_state()

        result = {
            "toc_count": len(self._toc_entries),
            "chapter_count": len(self._chapters),
            "chapters": [
                {
                    "number": ch["number"],
                    "title": ch["title"],
                    "start_page": ch["start_page"],
                    "end_page": ch.get("end_page", "?"),
                }
                for ch in self._chapters
            ],
            "elapsed_sec": round(elapsed, 1),
        }
        self.save_toc_result(result)

        if progress_callback:
            progress_callback(1.0, f"识别完成: {len(self._chapters)} 个章节 ({elapsed:.1f}s)")

        return result

    # ---------- Step 3: Generate All Chapters (Parallel) ----------

    def generate_all_chapters(
        self,
        output_dir: str,
        spec_name: str = "",
        subtitle: str = "",
        max_workers: int = 5,
        progress_callback=None,
    ) -> dict:
        """Generate all chapters in parallel.

        progress_callback receives dict:
          {"event": "progress"|"done", "overall_pct": float,
           "chapters": {idx: {"status": "pending"|"running"|"done"|"failed",
                              "pct": 0-1, "title": str, "ch_num": str}}}
        """
        if not self._chapters:
            return {"error": "未识别到章节。请先解析目录。"}
        if not self._extracted_text:
            return {"error": "未提取文本。请先上传并提取 PDF。"}

        if spec_name:
            self._spec_name = spec_name

        output_path = Path(output_dir)
        output_path.mkdir(parents=True, exist_ok=True)
        self._output_dir = str(output_path)
        self._save_state()

        total = len(self._chapters)

        # Split text
        if progress_callback:
            progress_callback({"event": "progress", "overall_pct": 0.0, "chapters": {}, "msg": "正在拆分章节..."})

        self._chapter_texts = split_by_chapter(self._extracted_text, self._chapters)

        chapters_path = output_path / "chapters.json"
        chapters_path.write_text(
            json.dumps(self._chapters, ensure_ascii=False, indent=2), encoding="utf-8")

        # Per-chapter state
        lock = threading.Lock()
        chapter_state: dict[int, dict] = {}
        for i, ch in enumerate(self._chapters):
            chapter_state[i] = {
                "status": "pending", "pct": 0.0,
                "title": ch.get("title", f"Chapter {ch['number']}"),
                "ch_num": f"{i + 1:02d}",
            }

        def _broadcast():
            if not progress_callback:
                return
            running_pct = sum(
                v["pct"] for v in chapter_state.values() if v["status"] in ("done", "running"))
            overall = running_pct / max(total, 1) if total > 0 else 0.0
            progress_callback({
                "event": "progress", "overall_pct": min(overall, 1.0),
                "chapters": dict(chapter_state),
            })

        def _gen_one(idx):
            ch = self._chapters[idx]
            ch_text = self._chapter_texts.get(ch["number"], "")
            if not ch_text.strip():
                with lock:
                    chapter_state[idx]["status"] = "failed"
                _broadcast()
                return idx, None

            with lock:
                chapter_state[idx]["status"] = "running"
            _broadcast()

            def _ch_cb(pct):
                with lock:
                    chapter_state[idx]["pct"] = pct
                _broadcast()

            try:
                _, meta = generate_chapter(
                    chapter_num=f"{idx + 1:02d}",
                    chapter_title=ch.get("title", f"Chapter {ch['number']}"),
                    chapter_text=ch_text,
                    spec_name=self._spec_name,
                    prev_file=f"{idx:02d}.html" if idx > 0 else "nav-placeholder",
                    next_file=f"{idx + 2:02d}.html" if idx + 1 < total else "nav-placeholder",
                    output_dir=str(output_path),
                    progress_callback=_ch_cb,
                )
                with lock:
                    chapter_state[idx]["status"] = "done"
                    chapter_state[idx]["pct"] = 1.0
                    ch["cn_title"] = meta.get("cn_title", "")
                    ch["card_points"] = meta.get("card_points", meta.get("learning_goals", [])[:3])
                _broadcast()
                return idx, meta
            except Exception as e:
                logger.error(f"Chapter {idx + 1} failed: {e}")
                with lock:
                    chapter_state[idx]["status"] = "failed"
                _broadcast()
                return idx, None

        _broadcast()

        # Parallel execution
        with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = [executor.submit(_gen_one, i) for i in range(total)]
            for _ in concurrent.futures.as_completed(futures):
                pass  # results collected via chapter_state

        # Generate index
        if progress_callback:
            progress_callback({"event": "progress", "overall_pct": 0.95, "chapters": dict(chapter_state),
                               "msg": "正在生成目录页..."})

        page_count = self._extracted_text.count("=== PAGE ")
        try:
            generate_index(chapters=self._chapters, spec_name=self._spec_name,
                           spec_subtitle=subtitle or "", output_dir=str(output_path),
                           page_count=page_count)
        except Exception as e:
            logger.error(f"Index failed: {e}")

        html_files = list(output_path.glob("*.html"))
        total_kb = sum(f.stat().st_size for f in html_files) // 1024
        generated_count = sum(1 for v in chapter_state.values() if v["status"] == "done")

        result = {
            "output_dir": str(output_path), "total_chapters": total,
            "generated": generated_count, "html_count": len(html_files),
            "total_kb": total_kb, "elapsed_sec": 0, "log": [],
        }

        if progress_callback:
            progress_callback({"event": "done", "overall_pct": 1.0,
                               "chapters": dict(chapter_state), "result": result})
        return result

    # ---------- Utilities ----------

    def get_extracted_text_preview(self, max_chars: int = 2000) -> str:
        if not self._extracted_text:
            return ""
        return self._extracted_text[:max_chars]

    def get_output_files(self, output_dir: str) -> list[dict]:
        p = Path(output_dir)
        if not p.exists():
            return []
        files = sorted(p.glob("*.html"), key=lambda f: f.name)
        return [
            {"name": f.name, "size_kb": f.stat().st_size // 1024, "path": str(f)}
            for f in files
        ]

    def read_output_file(self, output_dir: str, filename: str) -> str:
        filepath = Path(output_dir) / filename
        if not filepath.exists():
            return ""
        return filepath.read_text(encoding="utf-8")

    def create_zip(self, output_dir: str) -> bytes | None:
        """Create a ZIP archive of all HTML files in the output directory."""
        import zipfile
        import io
        p = Path(output_dir)
        if not p.exists():
            return None
        html_files = sorted(p.glob("*.html"))
        if not html_files:
            return None
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            for f in html_files:
                zf.writestr(f.name, f.read_text(encoding="utf-8"))
        return buf.getvalue()

    def reset_state(self):
        """Clear all persisted state."""
        for p in [_extracted_text_path(), _chapters_json_path(), _meta_json_path()]:
            if os.path.exists(p):
                os.remove(p)
        self._extracted_text = None
        self._chapters = []
        self._toc_entries = []
        self._chapter_texts = {}
        self._spec_name = "Technical Specification"
        self._uploaded_pdf = None
        self._output_dir = None

    def _detect_spec_name(self) -> str:
        if not self._extracted_text:
            return "Technical Specification"
        for line in self._extracted_text.split("\n")[:20]:
            line = line.strip()
            if (
                len(line) > 15
                and "Copyright" not in line
                and "Page" not in line
                and "=== " not in line
            ):
                if "Specification" in line or "Standard" in line or "Revision" in line:
                    return line[:100]
        return "Technical Specification"
