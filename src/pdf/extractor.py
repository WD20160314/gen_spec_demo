"""PDF text extraction and chapter parsing."""
import re
import logging
from pathlib import Path

logger = logging.getLogger(__name__)


def extract_full_text(
    pdf_path: str,
    output_txt: str | None = None,
    progress_callback=None,
) -> str:
    """Extract all text from a PDF file.

    Args:
        pdf_path: Path to the PDF file
        output_txt: Optional path to save text output
        progress_callback: Optional callable(pct, page, total) for progress updates

    Returns:
        Full extracted text with page markers
    """
    import pdfplumber

    logger.info(f"Extracting text from: {pdf_path}")
    result_parts = []

    with pdfplumber.open(pdf_path) as pdf:
        total = len(pdf.pages)
        report_every = max(5, total // 40)  # ~40 progress updates max
        for i in range(total):
            page_text = pdf.pages[i].extract_text()
            if page_text:
                result_parts.append(f"=== PAGE {i + 1} ===\n")
                result_parts.append(page_text + "\n\n")
            if (i + 1) % 50 == 0:
                logger.info(f"  Progress: {i + 1}/{total} pages")
            if progress_callback and ((i + 1) % report_every == 0 or i == total - 1):
                progress_callback((i + 1) / total, i + 1, total)

    full_text = "".join(result_parts)
    logger.info(f"Extracted {total} pages, {len(full_text):,} chars")

    if output_txt:
        output_path = Path(output_txt)
        output_path.write_text(full_text, encoding="utf-8")
        logger.info(f"Saved to: {output_path}")

    return full_text


def parse_page_range(text: str) -> int | None:
    """Parse page number from text like '...139' or '... 153'."""
    match = re.search(r'\.+\s*(\d+)\s*$', text.strip())
    if match:
        return int(match.group(1))
    return None


def extract_toc(text: str, max_pages: int = 35) -> list[dict]:
    """Extract table of contents structure from spec text.

    Uses multiple regex patterns to handle different TOC formats:
    - Dotted: "1.0 Introduction....................... 41"
    - Spaced: "1.0 Introduction     41"
    - Compact: "1.0 Introduction 41"
    """
    logger.info("Extracting TOC structure...")

    # Pattern 1: entries with trailing consecutive dots (UCIe, PCIe: "1.0 Title.......41")
    pattern_dots = re.compile(
        r'^(\d+(?:\.\d+)*)\.?\s+(.+?)\.{3,}\s*(\d+)\s*$', re.MULTILINE)

    # Pattern 2: entries where number+title and page are separated by 2+ spaces
    pattern_spaces = re.compile(
        r'^(\d+(?:\.\d+)*)\.?\s+(\S.{2,}?)\s{2,}(\d{1,5})\s*$', re.MULTILINE)

    # Pattern 3: space-separated dots (Cadence/CDN style: "1 Introduction . . . . 19")
    pattern_spaced_dots = re.compile(
        r'^(\d+)\s+(.+?)(?:\s\.)+\.?\s+(\d{1,5})\s*$', re.MULTILINE)

    pages = text.split("=== PAGE ")
    toc_pages = [p for p in pages if p.strip()][:max_pages]

    # Try dotted pattern first (more reliable), fall back to spaced
    toc_entries = []
    seen = set()

    for page_block in toc_pages:
        matches = pattern_dots.findall(page_block)
        if not matches:
            matches = pattern_spaces.findall(page_block)
        if not matches:
            matches = pattern_spaced_dots.findall(page_block)
        for num, title, page in matches:
            key = (num.strip(), int(page))
            if key in seen:
                continue
            seen.add(key)
            toc_entries.append({
                "number": num.strip(),
                "title": title.strip().rstrip("."),
                "page": int(page),
                "level": num.strip().count("."),
            })

    logger.info(f"Found {len(toc_entries)} TOC entries")
    return toc_entries


def identify_chapters(toc_entries: list[dict]) -> list[dict]:
    """Group TOC entries into top-level chapters.

    Multi-format detection, tried in priority order:
    1. ".0" format: "1.0", "2.0" at level 1 (UCIe, CXL, etc.)
    2. ".1" format: "1.1", "2.1" at level 1 (PCIe without top-level parent entries)
    3. Level-0 format: "1", "2" at level 0 (PCIe with "1. Introduction" style)
    4. Group-by-prefix: group all entries by their top-level number prefix
    """
    if not toc_entries:
        return []

    prelim_keywords = ["terms and definitions", "unit of measure", "reference document",
                       "revision history", "legal", "disclaimer", "terminology",
                       "abbreviation", "acronym", "about this", "preface", "conventions"]
    false_chapter_keywords = ["register", "bits", "offset", "bit ", "reserved", "field",
                              "limit upper", "limit lower", "r\\d+b", "dword"]

    def _is_valid(e: dict) -> bool:
        title_lower = e["title"].lower()
        if any(title_lower.startswith(kw) or title_lower == kw for kw in prelim_keywords):
            return False
        if any(kw in title_lower for kw in false_chapter_keywords):
            return False
        return True

    top_level = []

    # --- Method 1: Detect ".0" format (UCIe, CXL) ---
    # Most distinctive: chapters numbered "1.0", "2.0" at level 1
    # UCIe has level-0 prelim sections, so we must use .0 detection first
    dotted_0 = [e for e in toc_entries
                if e["level"] == 1 and e["number"].endswith(".0") and _is_valid(e)]
    if len(dotted_0) >= 2:
        top_level = dotted_0
        logger.info("Chapter detection: .0 format (%d chapters)", len(top_level))

    # --- Method 2: Use level-0 entries (PCIe with "1. Introduction" style) ---
    # Check level-0 BEFORE .1 grouping because many specs have level-0 chapter headings
    # alongside level-1 sub-sections
    if not top_level:
        level0 = [e for e in toc_entries if e["level"] == 0 and _is_valid(e)]
        # Only use level-0 if they look like sequential chapters (page numbers increase)
        if len(level0) >= 2:
            # Verify: level-0 entries should be sequential real chapters, not prelim sections
            # Check that at least half are NOT prelim (already filtered by _is_valid)
            # and page numbers are monotonically increasing
            pages_ok = all(
                level0[i]["page"] < level0[i + 1]["page"]
                for i in range(len(level0) - 1)
            )
            if pages_ok and len(level0) <= 50:
                top_level = level0
                logger.info("Chapter detection: level-0 format (%d chapters)", len(top_level))

    # --- Method 3: Group by ".1" prefix (PCIe without top-level parent entries) ---
    if not top_level:
        dotted_1 = [e for e in toc_entries
                    if e["level"] == 1 and e["number"].endswith(".1") and _is_valid(e)]
        if len(dotted_1) >= 2:
            chapters_by_num = {}
            for e in toc_entries:
                if e["level"] == 1 and _is_valid(e):
                    ch_num = e["number"].split(".")[0]
                    if ch_num not in chapters_by_num:
                        chapters_by_num[ch_num] = e
            def _sort_key(item):
                try:
                    return (0, int(item[0]))
                except ValueError:
                    return (1, ord(str(item[0])[0]) if item[0] else 0)
            top_level = [v for _, v in sorted(chapters_by_num.items(), key=_sort_key)]
            logger.info("Chapter detection: .1 group-by format (%d chapters)", len(top_level))

    # --- Method 4: Group all valid entries by top-level number prefix ---
    if not top_level:
        groups = {}
        for e in toc_entries:
            if not _is_valid(e):
                continue
            prefix = e["number"].split(".")[0]
            if prefix not in groups:
                groups[prefix] = e
        # Sort and take entries that look like chapter beginnings
        def _group_sort(item):
            try:
                return (0, int(item[0]))
            except ValueError:
                return (1, ord(str(item[0])[0]) if item[0] else 0)
        sorted_groups = sorted(groups.items(), key=_group_sort)
        # Filter: chapters should have page numbers in increasing order
        top_level = []
        last_page = 0
        for prefix, entry in sorted_groups:
            if entry["page"] > last_page:
                top_level.append(entry)
                last_page = entry["page"]
        if len(top_level) >= 2:
            logger.info("Chapter detection: prefix-group fallback (%d chapters)", len(top_level))

    # --- Method 5: Desperate fallback — take all entries at the most common level ---
    if not top_level:
        from collections import Counter
        level_counts = Counter(e["level"] for e in toc_entries if _is_valid(e))
        if level_counts:
            best_level = level_counts.most_common(1)[0][0]
            top_level = [e for e in toc_entries if e["level"] == best_level and _is_valid(e)]
            # Sort by page number, deduplicate by number prefix
            top_level.sort(key=lambda e: e["page"])
            seen_prefixes = set()
            deduped = []
            for e in top_level:
                prefix = e["number"].split(".")[0]
                if prefix not in seen_prefixes:
                    deduped.append(e)
                    seen_prefixes.add(prefix)
            top_level = deduped
            logger.info("Chapter detection: best-level fallback (level %d, %d chapters)",
                        best_level, len(top_level))

    # Build final chapter list
    chapters = []
    for i, entry in enumerate(top_level):
        next_entry = top_level[i + 1] if i + 1 < len(top_level) else None
        chapters.append({
            "number": entry["number"],
            "title": entry["title"],
            "start_page": entry["page"],
            "end_page": next_entry["page"] - 1 if next_entry else None,
        })

    logger.info("Identified %d chapters: %s",
                len(chapters),
                [(c["number"], c["title"][:40]) for c in chapters[:5]]
                + (["..."] if len(chapters) > 5 else []))
    return chapters


def split_by_chapter(full_text: str, chapters: list[dict]) -> dict[str, str]:
    """Split full text into per-chapter content blocks.

    Returns dict mapping chapter number to chapter text.
    """
    chapter_texts = {}
    pages = full_text.split("=== PAGE ")

    for ch in chapters:
        start = ch["start_page"]
        end = ch["end_page"] if ch["end_page"] else len(pages)

        ch_parts = []
        for p in pages:
            if not p.strip():
                continue
            try:
                # Page format: "1 ===\n...content..." after split by "=== PAGE "
                raw = p.split("\n")[0].strip()
                # Strip trailing "===" if present
                if raw.endswith("==="):
                    raw = raw[:-3].strip()
                page_num = int(raw)
            except (ValueError, IndexError):
                continue
            if start <= page_num <= end:
                ch_parts.append("=== PAGE " + p)

        chapter_text = "".join(ch_parts)
        chapter_texts[ch["number"]] = chapter_text
        logger.info(f"  Chapter {ch['number']}: pages {start}-{end}, {len(chapter_text):,} chars")

    return chapter_texts
