"""CLI entry point for gen_spec_demo."""
import argparse
import logging
import os
import sys
from pathlib import Path

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("gen_spec_demo")


def cmd_extract(args):
    """Extract full text from PDF."""
    from src.pdf import extract_full_text
    output = args.output or Path(args.pdf).stem + ".txt"
    extract_full_text(args.pdf, output)
    print(f"Text extracted to: {output}")


def cmd_toc(args):
    """Parse TOC and identify chapters from text file."""
    from src.pdf import extract_toc, identify_chapters

    text = Path(args.text).read_text(encoding="utf-8")
    entries = extract_toc(text, max_pages=args.max_pages)
    chapters = identify_chapters(entries)

    if args.json_output:
        import json
        data = json.dumps(chapters, ensure_ascii=False, indent=2)
        Path(args.json_output).write_text(data, encoding="utf-8")
        print(f"Chapters written to: {args.json_output}")
    else:
        for ch in chapters:
            print(f"  Chapter {ch['number']}: {ch['title']} (pages {ch['start_page']}-{ch.get('end_page', '?')})")


def cmd_generate(args):
    """Generate HTML chapter files."""
    import json
    from src.pdf import split_by_chapter
    from src.generator import generate_chapter

    text = Path(args.text).read_text(encoding="utf-8")
    chapters = json.loads(Path(args.chapters).read_text(encoding="utf-8"))

    # Split text by chapter
    chapter_texts = split_by_chapter(text, chapters)

    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)

    # Get spec name from text (first few lines)
    spec_name = args.spec_name or "Technical Specification"
    first_lines = text[:500]
    if not args.spec_name:
        for line in first_lines.split("\n"):
            line = line.strip()
            if line and len(line) > 10 and "Copyright" not in line and "Page" not in line:
                spec_name = line[:80]
                break

    for i, ch in enumerate(chapters):
        ch_num = f"{i + 1:02d}"
        ch_text = chapter_texts.get(ch["number"], "")

        if not ch_text.strip():
            logger.warning(f"No text found for chapter {ch['number']}, skipping")
            continue

        prev_file = f"{i:02d}.html" if i > 0 else "nav-placeholder"
        next_file = f"{i + 2:02d}.html" if i + 1 < len(chapters) else "nav-placeholder"

        generate_chapter(
            chapter_num=ch_num,
            chapter_title=ch.get("title", f"Chapter {ch['number']}"),
            chapter_text=ch_text,
            spec_name=spec_name,
            prev_file=prev_file,
            next_file=next_file,
            output_dir=str(output_dir),
        )

    print(f"Generated {len(chapters)} chapters in: {output_dir}")


def cmd_index(args):
    """Generate index.html catalog."""
    import json
    from src.generator import generate_index

    chapters = json.loads(Path(args.chapters).read_text(encoding="utf-8"))
    spec_name = args.spec_name or "Technical Specification"

    generate_index(
        chapters=chapters,
        spec_name=spec_name,
        spec_subtitle=args.subtitle or "",
        output_dir=args.output,
        page_count=args.pages,
    )
    print(f"Index generated at: {args.output}/index.html")


def cmd_web(args):
    """Launch the Streamlit web UI."""
    import streamlit.web.cli as stcli
    script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web_ui.py")
    sys.argv = [
        "streamlit", "run", script,
        "--server.port", str(args.port),
        "--server.headless", "true",
    ]
    stcli.main()


def cmd_all(args):
    """Run full pipeline: extract → toc → generate → index."""
    import json, tempfile
    from src.pdf import extract_full_text, extract_toc, identify_chapters, split_by_chapter
    from src.generator import generate_chapter, generate_index

    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)

    # Step 1: Extract
    logger.info("=== Step 1: Extract PDF ===")
    full_text = extract_full_text(args.pdf)

    # Step 2: Parse TOC
    logger.info("=== Step 2: Parse TOC ===")
    entries = extract_toc(full_text, max_pages=35)
    chapters = identify_chapters(entries)

    if not chapters:
        logger.error("No chapters found in TOC!")
        sys.exit(1)

    logger.info(f"Found {len(chapters)} chapters")

    # Save chapters JSON
    chapters_path = output_dir / "chapters.json"
    chapters_path.write_text(json.dumps(chapters, ensure_ascii=False, indent=2), encoding="utf-8")

    # Step 3: Split and generate each chapter
    logger.info("=== Step 3: Generate Chapters ===")
    chapter_texts = split_by_chapter(full_text, chapters)

    spec_name = args.spec_name or _detect_spec_name(full_text)

    for i, ch in enumerate(chapters):
        ch_num = f"{i + 1:02d}"
        ch_text = chapter_texts.get(ch["number"], "")

        if not ch_text.strip():
            logger.warning(f"No text for chapter {ch['number']}, skipping")
            continue

        prev_file = f"{i:02d}.html" if i > 0 else "nav-placeholder"
        next_file = f"{i + 2:02d}.html" if i + 1 < len(chapters) else "nav-placeholder"

        _, meta = generate_chapter(
            chapter_num=ch_num,
            chapter_title=ch.get("title", f"Chapter {ch['number']}"),
            chapter_text=ch_text,
            spec_name=spec_name,
            prev_file=prev_file,
            next_file=next_file,
            output_dir=str(output_dir),
        )

        # Enrich chapter dict with LLM metadata for index generation
        ch["cn_title"] = meta.get("cn_title", "")
        ch["card_points"] = meta.get("card_points", meta.get("learning_goals", [])[:3])

    # Step 4: Generate index
    logger.info("=== Step 4: Generate Index ===")
    generate_index(
        chapters=chapters,
        spec_name=spec_name,
        spec_subtitle=args.subtitle or "",
        output_dir=str(output_dir),
        page_count=full_text.count("=== PAGE "),
    )

    # Summary
    html_count = len(list(output_dir.glob("*.html")))
    total_size = sum(f.stat().st_size for f in output_dir.glob("*.html"))
    logger.info(f"=== Complete: {html_count} files, {total_size // 1024} KB in {output_dir} ===")


def _detect_spec_name(text: str) -> str:
    """Try to detect specification name from first page."""
    for line in text.split("\n")[:20]:
        line = line.strip()
        if len(line) > 15 and "Copyright" not in line and "Page" not in line and "=== " not in line:
            if "Specification" in line or "Standard" in line or "Revision" in line:
                return line[:100]
    return "Technical Specification"


def main():
    parser = argparse.ArgumentParser(
        description="Gen Spec Demo — 技术规范 PDF → HTML 讲解文档生成器",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python -m src.main extract spec.pdf -o output.txt     Extract text from PDF
  python -m src.main toc output.txt --json chapters.json  Parse TOC to JSON
  python -m src.main generate output.txt -c chapters.json -o output/   Generate HTML
  python -m src.main index -c chapters.json -o output/   Generate index.html
  python -m src.main all spec.pdf -o output/             Run full pipeline
  python -m src.main web                                  Launch web UI (default port 8501)
  python -m src.main web --port 8080                     Launch web UI on port 8080
        """,
    )
    sub = parser.add_subparsers(dest="command", help="Commands")

    # extract
    p_extract = sub.add_parser("extract", help="Extract text from PDF")
    p_extract.add_argument("pdf", help="Path to PDF file")
    p_extract.add_argument("-o", "--output", help="Output text file path")
    p_extract.set_defaults(func=cmd_extract)

    # toc
    p_toc = sub.add_parser("toc", help="Parse TOC from text")
    p_toc.add_argument("text", help="Path to extracted text file")
    p_toc.add_argument("--json", dest="json_output", help="Output JSON chapters")
    p_toc.add_argument("--max-pages", type=int, default=35, help="Pages to scan for TOC")
    p_toc.set_defaults(func=cmd_toc)

    # generate
    p_gen = sub.add_parser("generate", help="Generate HTML chapters")
    p_gen.add_argument("text", help="Path to extracted text file")
    p_gen.add_argument("-c", "--chapters", required=True, help="JSON chapters file")
    p_gen.add_argument("-o", "--output", required=True, help="Output directory")
    p_gen.add_argument("--spec-name", help="Specification name")
    p_gen.set_defaults(func=cmd_generate)

    # index
    p_idx = sub.add_parser("index", help="Generate index.html")
    p_idx.add_argument("-c", "--chapters", required=True, help="JSON chapters file")
    p_idx.add_argument("-o", "--output", required=True, help="Output directory")
    p_idx.add_argument("--spec-name", help="Specification name")
    p_idx.add_argument("--subtitle", help="Hero subtitle")
    p_idx.add_argument("--pages", type=int, default=0, help="Total page count")
    p_idx.set_defaults(func=cmd_index)

    # all
    p_all = sub.add_parser("all", help="Run full pipeline")
    p_all.add_argument("pdf", help="Path to PDF file")
    p_all.add_argument("-o", "--output", required=True, help="Output directory")
    p_all.add_argument("--spec-name", help="Specification name (auto-detected if omitted)")
    p_all.add_argument("--subtitle", help="Hero subtitle")
    p_all.set_defaults(func=cmd_all)

    # web
    p_web = sub.add_parser("web", help="Launch the Streamlit web UI")
    p_web.add_argument("--port", type=int, default=8501, help="Web server port (default: 8501)")
    p_web.set_defaults(func=cmd_web)

    args = parser.parse_args()
    if not args.command:
        parser.print_help()
        sys.exit(1)
    args.func(args)


if __name__ == "__main__":
    main()
