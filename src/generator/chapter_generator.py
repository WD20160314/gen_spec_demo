"""HTML chapter generator using LLM + templates."""
import json
import logging
from pathlib import Path
from src.llm.client import get_client

logger = logging.getLogger(__name__)

TEMPLATE_DIR = Path(__file__).resolve().parent.parent / "templates"


def _load_template(name: str) -> str:
    """Load HTML template file."""
    path = TEMPLATE_DIR / name
    if path.exists():
        return path.read_text(encoding="utf-8")
    logger.warning(f"Template not found: {path}, using inline defaults")
    return ""


def generate_chapter(
    chapter_num: str,
    chapter_title: str,
    chapter_text: str,
    spec_name: str,
    prev_file: str,
    next_file: str,
    output_dir: str,
    progress_callback=None,
) -> str:
    """Generate a single chapter HTML file.

    Args:
        chapter_num: Chapter number (e.g. "01")
        chapter_title: Chapter title
        chapter_text: Raw spec text for this chapter
        spec_name: Full specification name
        prev_file: Previous chapter filename (or "nav-placeholder")
        next_file: Next chapter filename (or "nav-placeholder")
        output_dir: Output directory path
        progress_callback: Optional callable(pct) for progress within this chapter (0.0-1.0)

    Returns:
        Tuple of (file_path, meta_dict) where meta_dict contains chapter metadata
    """
    client = get_client()

    def _report(pct):
        if progress_callback:
            progress_callback(pct)

    _report(0.05)

    # Get structured summary from LLM
    logger.info(f"Generating chapter {chapter_num}: {chapter_title}")
    meta = client.summarize_chapter(chapter_title, chapter_text)
    _report(0.40)

    # Use cn_title for display if available
    display_title = meta.get("cn_title", "") or chapter_title

    # Generate chapter body content via LLM
    body_html = client.generate_chapter(
        chapter_title=display_title,
        chapter_content=chapter_text,
        chapter_num=chapter_num,
        spec_name=spec_name,
    )
    _report(0.85)

    # Load template and compose
    template = _load_template("chapter_template.html")

    # Build navigation
    prev_html = _nav_link(prev_file, "nav-prev", "← 上一章")
    next_html = _nav_link(next_file, "nav-next", "下一章 →")

    # Compose full HTML
    difficulty_class = {
        "入门": "diff-beginner",
        "中级": "diff-intermediate",
        "高级": "diff-advanced",
    }.get(meta.get("difficulty", "中级"), "diff-intermediate")

    concept_tags_html = "".join(
        f'<span class="guide-concept-tag">{t}</span>'
        for t in meta.get("concept_tags", [])
    )

    learning_goals_html = "".join(
        f"<li>{g}</li>" for g in meta.get("learning_goals", [])
    )

    # Simple template substitution if template loaded, else use body as-is
    if template:
        full_html = template
        full_html = full_html.replace("{{SPEC_TITLE}}", spec_name)
        full_html = full_html.replace("{{CH_NUM}}", chapter_num)
        full_html = full_html.replace("{{CHAPTER_TITLE}}", display_title)
        full_html = full_html.replace("{{DIFF_CLASS}}", difficulty_class)
        full_html = full_html.replace("{{DIFFICULTY}}", meta.get("difficulty", "中级"))
        full_html = full_html.replace("{{AUDIENCE_ICON}}", "👤")
        full_html = full_html.replace("{{AUDIENCE}}", meta.get("audience", "技术读者"))
        full_html = full_html.replace("{{READING_TIME}}", meta.get("reading_time", "约25分钟"))
        full_html = full_html.replace("{{FOCUS}}", meta.get("audience", ""))
        full_html = full_html.replace("{{LEARNING_GOAL_1}}", meta.get("learning_goals", [""])[0] if len(meta.get("learning_goals", [])) > 0 else "")
        full_html = full_html.replace("{{LEARNING_GOAL_2}}", meta.get("learning_goals", [""])[1] if len(meta.get("learning_goals", [])) > 1 else "")
        full_html = full_html.replace("{{LEARNING_GOAL_3}}", meta.get("learning_goals", [""])[2] if len(meta.get("learning_goals", [])) > 2 else "")
        full_html = full_html.replace("{{LEARNING_GOAL_4}}", meta.get("learning_goals", [""])[3] if len(meta.get("learning_goals", [])) > 3 else "")
        full_html = full_html.replace("{{CONCEPT_TAG_1}}", meta.get("concept_tags", [""])[0] if len(meta.get("concept_tags", [])) > 0 else "")
        full_html = full_html.replace("{{CONCEPT_TAG_2}}", meta.get("concept_tags", [""])[1] if len(meta.get("concept_tags", [])) > 1 else "")
        full_html = full_html.replace("{{CONCEPT_TAG_3}}", meta.get("concept_tags", [""])[2] if len(meta.get("concept_tags", [])) > 2 else "")
        full_html = full_html.replace("{{CONCEPT_TAG_4}}", meta.get("concept_tags", [""])[3] if len(meta.get("concept_tags", [])) > 3 else "")
        full_html = full_html.replace("{{PREV_FILE}}", prev_file)
        full_html = full_html.replace("{{NEXT_FILE}}", next_file)
        full_html = full_html.replace("{{YEAR}}", "2026")
        full_html = full_html.replace("{{SPEC_NAME}}", spec_name)
        # Replace chapter body placeholder
        full_html = full_html.replace(
            '<!-- BODY: LLM-generated h3 sections with interactive diagrams (data-diagram), concept blocks, tables, summary, and self-check -->',
            body_html
        )
    else:
        full_html = body_html

    # Write file
    output_path = Path(output_dir) / f"{chapter_num}.html"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(full_html, encoding="utf-8")
    logger.info(f"  Wrote: {output_path} ({len(full_html):,} bytes)")

    _report(1.0)

    return str(output_path), meta


def generate_index(
    chapters: list[dict],
    spec_name: str,
    spec_subtitle: str,
    output_dir: str,
    page_count: int = 0,
) -> str:
    """Generate the catalog index.html page.

    Args:
        chapters: List of chapter dicts with number, title, and summary
        spec_name: Full specification name
        spec_subtitle: Tagline for the hero section
        output_dir: Output directory
        page_count: Total pages in the original spec

    Returns:
        Path to generated index.html
    """
    template = _load_template("index_template.html")
    if not template:
        logger.error("Index template not found")
        return ""

    # Build chapter cards
    cards_html = ""
    for i, ch in enumerate(chapters):
        num_str = f"{i + 1:02d}"
        appendix_class = ''

        cn_title = ch.get("cn_title", "")
        title = cn_title if cn_title else ch.get("title", f"Chapter {num_str}")
        points = ch.get("card_points", ["核心概念", "关键技术", "实践应用"])
        points_html = "".join(f"<li>{p}</li>" for p in points[:3])

        cards_html += f"""<a href="{num_str}.html" class="catalog-card-link">
<div class="catalog-card">
    <div class="card-number{appendix_class}">{num_str}</div>
    <div class="card-title">{title}</div>
    <ul class="card-points">{points_html}</ul>
    <div class="card-action">开始学习</div>
</div>
</a>\n"""

    # Fill template
    html = template
    html = html.replace("{{SPEC_TITLE}}", spec_name)
    html = html.replace("{{SPEC_SUBTITLE}}", spec_subtitle)
    html = html.replace("{{CHAPTER_COUNT}}", str(len(chapters)))
    html = html.replace("{{PAGE_COUNT}}", str(page_count))
    html = html.replace("{{DIAGRAM_COUNT}}", "30")
    html = html.replace("{{TECH_COUNT}}", str(len(chapters)))
    html = html.replace("{{TECH_LABEL}}", "技术章节")
    html = html.replace("{{ICON_1}}", "📘")
    html = html.replace("{{INFO_LABEL_1}}", "文档性质")
    html = html.replace("{{INFO_VALUE_1}}", "技术规范解读")
    html = html.replace("{{ICON_2}}", "🎯")
    html = html.replace("{{INFO_LABEL_2}}", "适合人群")
    html = html.replace("{{INFO_VALUE_2}}", "芯片/系统工程师")
    html = html.replace("{{ICON_3}}", "⚙️")
    html = html.replace("{{INFO_LABEL_3}}", "阅读建议")
    html = html.replace("{{INFO_VALUE_3}}", "逐章精读，配合原规范")
    html = html.replace("{{ICON_4}}", "📅")
    html = html.replace("{{INFO_LABEL_4}}", "生成依据")
    html = html.replace("{{INFO_VALUE_4}}", "原始规范 PDF")
    html = html.replace("{{YEAR}}", "2026")
    html = html.replace("{{SPEC_NAME}}", spec_name)

    # Insert cards
    html = html.replace("<!-- CHAPTER CARDS GO HERE -->", cards_html)

    # Write file
    output_path = Path(output_dir) / "index.html"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(html, encoding="utf-8")
    logger.info(f"Index written: {output_path} ({len(html):,} bytes)")

    return str(output_path)


def _nav_link(filename: str, css_class: str, text: str) -> str:
    """Generate a navigation link or placeholder."""
    if filename == "nav-placeholder":
        return '<span class="nav-placeholder"></span>'
    return f'<a href="{filename}" class="{css_class}">{text}</a>'
