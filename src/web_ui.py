"""Streamlit web UI for gen_spec_demo — 技术规范 PDF → HTML 讲解文档生成器."""
import streamlit as st
import sys
import os
import time
import threading
import queue
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from src.web_api import GenSpecAPI
from src.config.settings import settings

st.set_page_config(
    page_title="技术规范讲解文档生成器",
    page_icon="📘",
    layout="wide",
)

st.title("📘 技术规范 PDF → HTML 讲解文档生成器")
st.caption("上传技术规范 PDF，自动提取、分析章节，生成带交互式图表的讲解文档")

# API instance — state is disk-persisted, so it survives reruns
api = GenSpecAPI()

# --- Initialize session state keys ---
for key in [
    "pdf_extracted", "extract_result",
    "toc_parsed", "toc_result",
    "generation_done", "gen_result", "gen_output_dir",
]:
    if key not in st.session_state:
        st.session_state[key] = None if key.endswith("_result") or key.endswith("_dir") else False

# Sync session_state with API disk-persisted state (survives browser restart)
if api.has_extracted_text and not st.session_state.get("pdf_extracted"):
    st.session_state["pdf_extracted"] = True
    disk_result = api.get_extract_result()
    if disk_result:
        st.session_state["extract_result"] = disk_result
if api.has_chapters and not st.session_state.get("toc_parsed"):
    st.session_state["toc_parsed"] = True
    disk_result = api.get_toc_result()
    if disk_result:
        st.session_state["toc_result"] = disk_result

TABS = st.tabs(["📄 PDF 上传与提取", "📑 目录解析", "🤖 章节生成", "📊 结果查看"])


# ============================================================
# Helper functions (must be defined before use)
# ============================================================

def _show_step_status(session_key: str, result_key: str, fields: list[tuple]):
    """Display a step's status badge and metrics.

    fields is a list of (label, dict_key, [thousands_sep, [suffix]])
    """
    if st.session_state.get(session_key):
        result = st.session_state.get(result_key) or {}
        st.success("✅ 已完成")

        cols = st.columns(len(fields))
        for i, fdef in enumerate(fields):
            label = fdef[0]
            key = fdef[1]
            comma = len(fdef) > 2 and fdef[2]
            suffix = fdef[3] if len(fdef) > 3 else ""
            val = result.get(key, "-")
            if comma and isinstance(val, (int, float)):
                display = f"{val:,}{suffix}"
            else:
                display = f"{val}{suffix}"
            cols[i].metric(label, display)
    else:
        st.info("⏳ 等待执行")


def _show_file_card(file_info: dict, output_dir: str, api: GenSpecAPI):
    """Show a file card with preview and download."""
    c1, c2 = st.columns([4, 1])
    with c1:
        st.markdown(f"**📄 {file_info['name']}** ({file_info['size_kb']} KB)")
    with c2:
        content = api.read_output_file(output_dir, file_info["name"])
        if content:
            st.download_button(
                "📥 下载", content, file_info["name"], "text/html",
                key=f"dl_{file_info['name']}",
            )
    content = api.read_output_file(output_dir, file_info["name"])
    if content:
        with st.expander("👁 预览", expanded=(file_info["name"] == "index.html")):
            st.html(content)


def _show_chapter_card(file_info: dict, output_dir: str, api: GenSpecAPI):
    """Show a compact chapter card with prominent download."""
    with st.container(border=True):
        content = api.read_output_file(output_dir, file_info["name"])
        if content:
            # Filename as clickable download button
            st.download_button(
                f"📥 {file_info['name']} ({file_info['size_kb']} KB)",
                content,
                file_info["name"],
                "text/html",
                key=f"dl_ch_{file_info['name']}",
                use_container_width=True,
            )
            with st.expander("👁 预览", expanded=False):
                st.html(content)
        else:
            st.markdown(f"**{file_info['name']}**")
            st.caption(f"{file_info['size_kb']} KB")


# ============================================================
# TAB 1: PDF Upload & Extract
# ============================================================
with TABS[0]:
    col1, col2 = st.columns([1, 1])

    with col1:
        st.subheader("📤 上传技术规范 PDF")

        uploaded_file = st.file_uploader(
            "拖拽或选择技术规范 PDF 文件（最大 200MB）",
            type=["pdf"],
            accept_multiple_files=False,
            key="pdf_uploader",
            help="支持 PCIe、UCIe、CXL 等技术规范 PDF，最大 200MB",
        )

        if uploaded_file:
            do_extract = st.button(
                "🚀 开始提取", type="primary", use_container_width=True,
                key="btn_extract",
            )

            if do_extract:
                st.session_state["_extract_running"] = True
                st.session_state["_uploaded_file_obj"] = uploaded_file

        # --- Running state (main thread, progress via callbacks) ---
        if st.session_state.get("_extract_running"):
            progress_bar = st.progress(0)
            status_text = st.empty()
            elapsed_placeholder = st.empty()

            start_time = time.time()
            status_text.markdown("**状态**: 🔄 正在提取 PDF 文本...")
            elapsed_placeholder.caption("正在处理中，大文件可能需要 10-15 分钟...")

            def update_progress(pct, msg):
                progress_bar.progress(pct)
                status_text.markdown(f"**状态**: 🔄 {msg}")

            try:
                file_obj = st.session_state.get("_uploaded_file_obj")
                if file_obj is None:
                    status_text.markdown("**状态**: ❌ 未找到上传文件，请重新上传")
                    st.session_state["_extract_running"] = False
                else:
                    result = api.upload_and_extract(file_obj, progress_callback=update_progress)
                    elapsed = time.time() - start_time
                    progress_bar.progress(1.0)
                    status_text.markdown(f"**状态**: ✅ 提取完成!")
                    elapsed_placeholder.caption(
                        f"⏱ 耗时 {elapsed:.0f} 秒 | {result['pages']} 页, {result['chars']:,} 字符"
                    )
                    st.session_state["pdf_extracted"] = True
                    st.session_state["extract_result"] = result
                    st.session_state["toc_parsed"] = False
                    st.session_state["toc_result"] = None
                    st.session_state["generation_done"] = False
                    st.session_state["gen_result"] = None
            except Exception as e:
                status_text.markdown(f"**状态**: ❌ 提取失败")
                elapsed_placeholder.error(f"错误: {e}")

            st.session_state["_extract_running"] = False
            st.session_state["_uploaded_file_obj"] = None
            st.rerun()
            time.sleep(1)
            st.rerun()

    with col2:
        st.subheader("📋 提取状态")
        _show_step_status(
            "pdf_extracted",
            "extract_result",
            fields=[
                ("总页数", "pages"),
                ("总字符数", "chars", True),
                ("文件名", "filename"),
                ("耗时", "elapsed_sec", False, "s"),
            ],
        )

        if api.has_extracted_text:
            st.divider()
            st.subheader("📄 文本预览")
            preview = api.get_extracted_text_preview(max_chars=3000)
            with st.expander("查看提取文本前 3000 字符", expanded=False):
                st.text(preview)

# ============================================================
# TAB 2: Parse TOC
# ============================================================
with TABS[1]:
    st.subheader("📑 目录结构解析")

    if not api.has_extracted_text:
        st.warning("⚠️ 请先在「PDF 上传与提取」页面上传并提取 PDF")
    else:
        col1, col2 = st.columns([1, 1])

        with col1:
            do_parse = st.button(
                "🔍 解析章节目录", type="primary", use_container_width=True,
                key="btn_parse_toc",
            )

            if do_parse:
                st.session_state["_toc_running"] = True

        # --- Running state (main thread) ---
        if st.session_state.get("_toc_running"):
            progress_bar = st.progress(0)
            status_text = st.empty()
            elapsed_placeholder = st.empty()

            start_time = time.time()
            status_text.markdown("**状态**: 🔄 正在扫描目录...")
            elapsed_placeholder.caption("正在识别章节结构，请耐心等待...")

            def update_progress(pct, msg):
                progress_bar.progress(pct)
                status_text.markdown(f"**状态**: 🔄 {msg}")

            try:
                result = api.parse_toc(progress_callback=update_progress)
                elapsed = time.time() - start_time
                progress_bar.progress(1.0)

                if "error" in result:
                    status_text.markdown(f"**状态**: ❌ 解析失败")
                    elapsed_placeholder.error(result["error"])
                else:
                    status_text.markdown(f"**状态**: ✅ 解析完成!")
                    elapsed_placeholder.caption(
                        f"⏱ 耗时 {elapsed:.0f} 秒 | {result['chapter_count']} 个章节, {result['toc_count']} 个 TOC 条目"
                    )
                    st.session_state["toc_parsed"] = True
                    st.session_state["toc_result"] = result
                    st.session_state["generation_done"] = False
                    st.session_state["gen_result"] = None
            except Exception as e:
                status_text.markdown(f"**状态**: ❌ 解析失败")
                elapsed_placeholder.error(f"错误: {e}")

            st.session_state["_toc_running"] = False
            time.sleep(0.5)
            st.rerun()

        with col2:
            _show_step_status(
                "toc_parsed",
                "toc_result",
                fields=[
                    ("TOC 条目数", "toc_count"),
                    ("识别章节数", "chapter_count"),
                    ("耗时", "elapsed_sec", False, "s"),
                ],
            )

        # Chapter list
        if api.has_chapters:
            st.divider()
            st.subheader(f"📋 章节列表 ({api.chapter_count} 个)")

            chapters = api.get_chapters()
            table_data = [
                {
                    "章节编号": ch["number"],
                    "标题": ch["title"],
                    "起始页": ch["start_page"],
                    "结束页": ch.get("end_page", "?"),
                }
                for ch in chapters
            ]

            st.dataframe(
                table_data,
                use_container_width=True,
                hide_index=True,
                column_config={
                    "章节编号": st.column_config.TextColumn(width="small"),
                    "标题": st.column_config.TextColumn(width="large"),
                    "起始页": st.column_config.NumberColumn(width="small"),
                    "结束页": st.column_config.TextColumn(width="small"),
                },
            )

# ============================================================
# TAB 3: Generate Chapters
# ============================================================
with TABS[2]:
    st.subheader("🤖 生成讲解文档")

    if not api.has_chapters:
        st.warning("⚠️ 请先完成「目录解析」")
    else:
        col1, col2 = st.columns([1, 1])
        with col1:
            spec_name = st.text_input(
                "规范名称",
                value=api.spec_name,
                key="input_spec_name",
                help="用于显示的规范全称，可手动修改",
            )
        with col2:
            subtitle = st.text_input(
                "副标题 (可选)",
                value="",
                placeholder="如: 芯片互连技术标准解读",
                key="input_subtitle",
                help="在 index 页面 Hero 区展示的副标题",
            )

        default_output = os.path.join(
            os.path.dirname(settings.default_output_dir), "web_output"
        )
        output_dir = st.text_input(
            "输出目录",
            value=st.session_state.get("gen_output_dir") or default_output,
            key="input_output_dir",
            help="生成的 HTML 文件存放位置",
        )

        do_generate = st.button(
            "🚀 生成全部章节", type="primary", use_container_width=True,
            key="btn_generate",
            disabled=(api.chapter_count == 0),
        )

        if api.chapter_count == 0:
            st.warning("⚠️ 未找到有效章节，请检查 TOC 解析结果")

        if do_generate:
            st.session_state["_gen_running"] = True
            st.session_state["gen_output_dir"] = output_dir

        # --- Running state (parallel chapters with per-chapter progress) ---
        if st.session_state.get("_gen_running"):
            st.divider()

            # Start background thread on first run
            if "_gen_start" not in st.session_state:
                _q = []  # plain list — survives Streamlit reruns (serializable)
                _lock = threading.Lock()
                st.session_state["_gen_queue"] = _q
                st.session_state["_gen_start"] = time.time()

                def _run_generation():
                    try:
                        def cb(data):
                            with _lock:
                                _q.append(("progress", data))
                        result = api.generate_all_chapters(
                            output_dir=output_dir,
                            spec_name=spec_name,
                            subtitle=subtitle,
                            progress_callback=cb,
                        )
                        with _lock:
                            _q.append(("done", result))
                    except Exception as e:
                        with _lock:
                            _q.append(("error", str(e)))

                t = threading.Thread(target=_run_generation, daemon=True)
                t.start()

            # Poll progress from list (thread-safe: only appends, we read snapshot)
            elapsed = time.time() - st.session_state["_gen_start"]
            items = list(st.session_state["_gen_queue"])  # copy for safe iteration
            last_data = {"overall_pct": 0.0, "chapters": {}, "event": "progress"}
            done = False
            result = None

            for item in items:
                if item[0] == "progress":
                    last_data = item[1]
                elif item[0] == "done":
                    result = item[1]
                    done = True
                elif item[0] == "error":
                    last_data = {"overall_pct": 0.0, "chapters": {}, "event": "error", "msg": item[1]}
                    done = True

            if not done:
                chapters = last_data.get("chapters", {})
                overall_pct = last_data.get("overall_pct", 0.0)

                # Overall progress bar
                st.markdown(f"### 🔧 并行生成 {api.chapter_count} 个章节中...")
                st.progress(overall_pct)
                st.caption(f"⏱ 已运行 {elapsed:.0f} 秒 | 总进度 {overall_pct*100:.0f}%")

                # Per-chapter progress grid
                if chapters:
                    cols_per_row = 3
                    items = sorted(chapters.items(), key=lambda x: x[0])
                    for row_start in range(0, len(items), cols_per_row):
                        cols = st.columns(cols_per_row)
                        for j, (idx, ch_data) in enumerate(items[row_start:row_start + cols_per_row]):
                            with cols[j]:
                                status = ch_data.get("status", "pending")
                                ch_num = ch_data.get("ch_num", f"{idx + 1:02d}")
                                title = ch_data.get("title", "")[:40]
                                ch_pct = ch_data.get("pct", 0.0)

                                icon = {"pending": "⬜", "running": "🔄", "done": "✅", "failed": "❌"}.get(status, "⬜")
                                st.markdown(f"**{icon} {ch_num}** {title}")
                                if status == "running":
                                    st.progress(ch_pct)
                                elif status == "done":
                                    st.progress(1.0)
                                elif status == "failed":
                                    st.caption("❌ 失败")
                                else:
                                    st.caption("⏳ 等待中")

                time.sleep(1.0)
                st.rerun()

            # All done
            st.markdown(f"### ✅ 全部章节生成完成!")
            overall_elapsed = result.get("elapsed_sec", elapsed) if result else elapsed
            st.caption(f"⏱ 总耗时 {overall_elapsed:.0f}s | 输出: {output_dir}")

            if result and "error" not in result:
                chapters = last_data.get("chapters", {})
                # Show final chapter status grid
                if chapters:
                    cols_per_row = 3
                    items = sorted(chapters.items(), key=lambda x: x[0])
                    for row_start in range(0, len(items), cols_per_row):
                        cols = st.columns(cols_per_row)
                        for j, (idx, ch_data) in enumerate(items[row_start:row_start + cols_per_row]):
                            with cols[j]:
                                status = ch_data.get("status", "pending")
                                ch_num = ch_data.get("ch_num", f"{idx + 1:02d}")
                                title = ch_data.get("title", "")[:40]
                                icon = {"done": "✅", "failed": "❌"}.get(status, "⬜")
                                st.markdown(f"**{icon} {ch_num}** {title}")

                st.success(f"成功生成 {result['generated']}/{result['total_chapters']} 个章节")
                st.session_state["generation_done"] = True
                st.session_state["gen_result"] = result
                st.session_state["gen_output_dir"] = output_dir
            else:
                err = result.get("error", "") if result else last_data.get("msg", "")
                st.error(f"生成过程中出现错误: {err}")

            for k in ("_gen_queue", "_gen_start"):
                if k in st.session_state:
                    del st.session_state[k]
            st.session_state["_gen_running"] = False
            time.sleep(1)
            st.rerun()

        # --- Result summary ---
        if st.session_state["generation_done"] and not st.session_state.get("_gen_running"):
            result = st.session_state.get("gen_result", {})
            if result:
                st.divider()
                st.subheader("✅ 生成结果")
                mc1, mc2, mc3, mc4 = st.columns(4)
                mc1.metric("章节总数", result.get("total_chapters", 0))
                mc2.metric("成功生成", result.get("generated", 0))
                mc3.metric("HTML 文件数", result.get("html_count", 0))
                mc4.metric("总大小 (KB)", result.get("total_kb", 0))

                st.info(
                    f"📁 输出目录: `{result.get('output_dir', '')}`  |  "
                    f"⏱ 总耗时: {result.get('elapsed_sec', 0)}s"
                )

                # Download all button right after generation
                out_dir = result.get("output_dir", "")
                if out_dir:
                    zip_bytes = api.create_zip(out_dir)
                    if zip_bytes:
                        st.download_button(
                            f"📦 下载全部文件 (ZIP, {result.get('total_kb', 0)} KB, {result.get('generated', 0)} 章)",
                            zip_bytes,
                            "all_chapters.zip",
                            "application/zip",
                            type="primary",
                        )

                if result.get("log"):
                    with st.expander("📋 详细日志", expanded=False):
                        st.code("\n".join(result["log"]), language=None)

# ============================================================
# TAB 4: Results
# ============================================================
with TABS[3]:
    st.subheader("📊 查看生成的文档")

    output_dir = st.text_input(
        "输出目录路径",
        value=st.session_state.get("gen_output_dir") or os.path.join(
            os.path.dirname(settings.default_output_dir), "web_output"
        ),
        key="results_output_dir",
    )

    refresh_col, _ = st.columns([1, 3])
    if refresh_col.button("🔄 刷新文件列表", use_container_width=True):
        st.rerun()

    files = api.get_output_files(output_dir)

    if not files:
        st.info("📭 暂无生成的文件。请先在「章节生成」页面生成文档，或检查输出目录路径。")
    else:
        st.success(f"找到 {len(files)} 个 HTML 文件")

        # --- Download All ZIP button ---
        total_kb = sum(f["size_kb"] for f in files)
        zip_bytes = api.create_zip(output_dir)
        if zip_bytes:
            st.download_button(
                f"📦 下载全部文件 (ZIP, {total_kb} KB, {len(files)} 个文件)",
                zip_bytes,
                "all_chapters.zip",
                "application/zip",
                type="primary",
                use_container_width=True,
            )

        index_file = None
        chapter_files = []
        for f in files:
            if f["name"] == "index.html":
                index_file = f
            else:
                chapter_files.append(f)

        if index_file:
            st.divider()
            st.subheader("🏠 目录页")
            with st.container(border=True):
                _show_file_card(index_file, output_dir, api)

        if chapter_files:
            st.divider()
            st.subheader(f"📖 章节文件 ({len(chapter_files)}) — 点击文件名直接下载")
            cols_per_row = 3
            for i in range(0, len(chapter_files), cols_per_row):
                row_cols = st.columns(cols_per_row)
                for j in range(cols_per_row):
                    idx = i + j
                    if idx < len(chapter_files):
                        with row_cols[j]:
                            _show_chapter_card(chapter_files[idx], output_dir, api)


# ============================================================
# Sidebar
# ============================================================
with st.sidebar:
    st.header("⚙️ 系统配置")

    st.markdown(f"""
    **LLM 模型**: `{settings.llm_model}`
    **LLM 端点**: `{settings.llm_base_url}`
    **每章最大字符**: `{settings.max_chars_per_chapter:,}`
    **温度**: `{settings.temperature}`
    **Max Tokens**: `{settings.max_tokens}`
    """)

    st.divider()

    api_key_ok = len(settings.llm_api_key) > 10
    st.markdown(f"**API Key**: {'✅ 已配置' if api_key_ok else '⚠️ 未配置'}")

    st.divider()

    st.markdown(f"""
    ### 📊 当前进度
    - PDF 提取: {'✅' if api.has_extracted_text else '⬜'}
    - 目录解析: {'✅' if api.has_chapters else '⬜'} ({api.chapter_count} 章)
    - 文档生成: {'✅' if st.session_state.get('generation_done') else '⬜'}
    """)

    if st.button("🗑 重置全部状态", type="secondary", use_container_width=True):
        api.reset_state()
        for key in [
            "pdf_extracted", "extract_result",
            "toc_parsed", "toc_result",
            "generation_done", "gen_result", "gen_output_dir",
            "_extract_running", "_toc_running", "_gen_running",
            "_uploaded_file_obj",
        ]:
            if key in st.session_state:
                st.session_state[key] = None if key.endswith("_result") or key.endswith("_dir") else False
        st.rerun()

    st.divider()

    st.markdown("""
    ### 使用说明
    1. **上传 PDF** — 在「PDF 上传与提取」上传技术规范
    2. **解析目录** — 自动识别章节结构
    3. **生成文档** — LLM 逐章生成讲解内容
    4. **查看结果** — 在线预览或下载 HTML 文件

    ### 生成内容
    - 交互式协议栈图 (stack)
    - 组件拓扑图 (topology)
    - 流程图 (flow)
    - 数据对比表格
    - 概念标注与提示
    - 自测题与答案

    ### 配置
    编辑 `.env` 文件设置 LLM API
    """)
