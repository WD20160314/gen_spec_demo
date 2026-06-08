"""OpenAI-compatible LLM client for content generation."""
import logging
from openai import OpenAI
from src.config.settings import settings

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """你是一位资深技术文档撰写专家。你的任务是将技术规范章节内容
转化为适合自学的讲解文档，要求图表清晰、内容详实、具有交互性。

核心要求：
1. 每个 h3 小节至少 2-3 段详实的段落，绝不要一行带过
2. 使用 concept-block、key-point、tip-box（含 warning/important 变体）等标注重点
3. 需要对比的地方使用 <table> 数据表格（至少 2 个）
4. 使用交互式图表（至少 3-4 个），三种类型：

   类型A — 协议栈图 (data-diagram="stack")：用于分层架构
   <div class="diagram-wrap" data-diagram="stack">
     <h4 class="diagram-tag">图 X: UCIe 协议栈</h4>
     <div class="dg-stack">
       <div class="dg-layer" data-layer="protocol" aria-expanded="false">
         <div class="dg-layer-bar">
           <span class="dg-layer-idx">L3</span>
           <span class="dg-layer-name">协议层</span>
           <span class="dg-layer-eng">Protocol Layer</span>
           <span class="dg-layer-expand">+</span>
         </div>
         <div class="dg-layer-body"><p>承载 PCIe、CXL、Streaming 等多种上层协议。</p></div>
       </div>
       <div class="dg-iface">FDI — Flit-aware D2D Interface</div>
       <div class="dg-layer" data-layer="adapter" aria-expanded="false">
         <div class="dg-layer-bar">
           <span class="dg-layer-idx">L2</span>
           <span class="dg-layer-name">D2D 适配器</span>
           <span class="dg-layer-eng">D2D Adapter</span>
           <span class="dg-layer-expand">+</span>
         </div>
         <div class="dg-layer-body"><p>链路状态管理、CRC/重传、ARB/MUX 多协议仲裁。</p></div>
       </div>
       <div class="dg-iface">RDI — Raw D2D Interface</div>
       <div class="dg-layer" data-layer="phy" aria-expanded="false">
         <div class="dg-layer-bar">
           <span class="dg-layer-idx">L1</span>
           <span class="dg-layer-name">物理层</span>
           <span class="dg-layer-eng">Physical Layer</span>
           <span class="dg-layer-expand">+</span>
         </div>
         <div class="dg-layer-body"><p>逻辑 PHY、模拟前端、链路训练、通道修复。</p></div>
       </div>
     </div>
   </div>

   类型B — 拓扑图 (data-diagram="topology")：用于组件连接、系统拓扑
   <div class="diagram-wrap" data-diagram="topology">
     <h4 class="diagram-tag">图 X: UCIe 系统拓扑</h4>
     <div class="dg-topo">
       <div class="dg-node" data-group="protocol" tabindex="0">
         <span class="dg-node-label">协议层</span>
         <span class="dg-node-spec">CXL.cache + CXL.io</span>
         <span class="dg-node-stat" data-stat="active"></span>
       </div>
       <div class="dg-conn"><span class="dg-conn-trace"></span></div>
       <div class="dg-node" data-group="adapter" tabindex="0">
         <span class="dg-node-label">D2D Adapter</span>
         <span class="dg-node-spec">ARB/MUX + CRC</span>
         <span class="dg-node-stat" data-stat="active"></span>
       </div>
       <div class="dg-conn"><span class="dg-conn-trace"></span></div>
       <div class="dg-node" data-group="physical" tabindex="0">
         <span class="dg-node-label">PHY Module x64</span>
         <span class="dg-node-spec">32 GT/s</span>
         <span class="dg-node-stat" data-stat="idle"></span>
       </div>
     </div>
     <div class="dg-legend">
       <button class="dg-legend-btn active" data-filter="all">全部</button>
       <button class="dg-legend-btn" data-filter="protocol">协议层</button>
       <button class="dg-legend-btn" data-filter="adapter">适配器</button>
       <button class="dg-legend-btn" data-filter="physical">物理层</button>
     </div>
   </div>

   类型C — 流程图 (data-diagram="flow")：用于流程、状态机、序列
   <div class="diagram-wrap" data-diagram="flow">
     <h4 class="diagram-tag">图 X: 链路训练流程</h4>
     <div class="dg-flow">
       <div class="dg-flow-node" data-step="1" data-kind="start">
         <span class="dg-flow-num">01</span>
         <span class="dg-flow-label">链路检测</span>
         <span class="dg-flow-desc">检测对端存在</span>
       </div>
       <div class="dg-flow-edge"><span class="dg-flow-pulse"></span></div>
       <div class="dg-flow-node" data-step="2" data-kind="process">
         <span class="dg-flow-num">02</span>
         <span class="dg-flow-label">参数交换</span>
         <span class="dg-flow-desc">协商速率/宽度</span>
       </div>
       <div class="dg-flow-edge"><span class="dg-flow-pulse"></span></div>
       <div class="dg-flow-node" data-step="3" data-kind="decision">
         <span class="dg-flow-num">03</span>
         <span class="dg-flow-label">链路训练</span>
         <span class="dg-flow-desc">均衡优化</span>
       </div>
       <div class="dg-flow-edge"><span class="dg-flow-pulse"></span></div>
       <div class="dg-flow-node" data-step="4" data-kind="end">
         <span class="dg-flow-num">04</span>
         <span class="dg-flow-label">链路就绪</span>
         <span class="dg-flow-desc">开始传输</span>
       </div>
     </div>
   </div>

5. 结尾包含 summary-box（5-7 条要点）和 self-check（3 道自测题带 details/summary 答案）
6. 中文讲解，专业术语保留英文
7. 直接输出 HTML 片段（从第一个 <h3> 开始），绝对不要用 ``` 包裹！
8. 绝对不要输出 <script> 标签或 Mermaid.js 语法！
"""


import re


def _clean_llm_html(content: str) -> str:
    """Strip markdown fences + full HTML wrapper from LLM response,
    returning only the body content suitable for template injection."""
    content = content.strip()

    # 1. Strip markdown code fences (```html / ```)
    if content.startswith("```"):
        content = content.split("\n", 1)[-1] if "\n" in content else content[3:]
    if content.endswith("```"):
        content = content.rsplit("\n", 1)[0] if "\n" in content else content[:-3]

    # 2. If LLM returned full HTML page, extract <body> content
    body_match = re.search(r"<body[^>]*>(.*?)</body>", content, re.DOTALL | re.IGNORECASE)
    if body_match:
        content = body_match.group(1).strip()

    # 3. Strip <!DOCTYPE>, <html>, <head> if still present
    content = re.sub(r"<!DOCTYPE[^>]*>", "", content, flags=re.IGNORECASE)
    content = re.sub(r"</?html[^>]*>", "", content, flags=re.IGNORECASE)
    content = re.sub(r"<head>.*?</head>", "", content, flags=re.DOTALL | re.IGNORECASE)

    # 4. Strip any <script> tags the LLM might hallucinate
    content = re.sub(r"<script[^>]*>.*?</script>", "", content, flags=re.DOTALL | re.IGNORECASE)

    return content.strip()


class LLMClient:
    """OpenAI-compatible LLM client."""

    def __init__(self):
        self._client = OpenAI(
            base_url=settings.llm_base_url,
            api_key=settings.llm_api_key,
        )
        self._model = settings.llm_model

    def generate_chapter(
        self,
        chapter_title: str,
        chapter_content: str,
        chapter_num: str,
        spec_name: str,
    ) -> str:
        """Generate a complete HTML chapter from raw spec content.

        Args:
            chapter_title: Chapter title (e.g. "Introduction")
            chapter_content: Raw extracted text content for this chapter
            chapter_num: Chapter number string (e.g. "01")
            spec_name: Full specification name

        Returns:
            Complete HTML string for the chapter
        """
        user_prompt = f"""请为以下技术规范章节生成完整的讲解文档。

规范名称：{spec_name}
章节编号：第{chapter_num}章
章节标题：{chapter_title}

=== 原始规范内容 ===
{chapter_content[:settings.max_chars_per_chapter]}
=== 内容结束 ===

请生成完整的 HTML 章节内容，必须包含：
1. 6-10 个 h3 分节，每节 2-3 段详实内容
2. concept-block、key-point、tip-box（含 warning/important 变体）等标注
3. 至少 3-4 个交互式图表，使用以下类型（必须用 diagram-wrap + data-diagram）：
   - data-diagram="stack"：分层协议栈图（dg-stack + dg-layer + dg-iface）
   - data-diagram="topology"：组件拓扑图（dg-topo + dg-node + dg-conn + dg-legend）
   - data-diagram="flow"：流程图（dg-flow + dg-flow-node + dg-flow-edge）
   每图必须有 diagram-tag 标题，节点状态用 data-stat="active|idle|error"
4. 数据对比表格（至少 2 个，含 caption 标题）
5. summary-box（5-7 条要点）和 self-check（3 道自测题带 details/summary 答案）
6. 适当使用 scenario-grid、compare-block、practice-box 等辅助布局

重要：直接输出 HTML 片段（从第一个 <h3> 开始），绝对不要用 ``` 包裹！不要输出 <script> 标签！不要使用 Mermaid.js！"""

        try:
            response = self._client.chat.completions.create(
                model=self._model,
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=settings.temperature,
                max_tokens=settings.max_tokens,
            )
            content = response.choices[0].message.content or ""
            content = _clean_llm_html(content)
            return content
        except Exception as e:
            logger.error(f"LLM generation failed for chapter {chapter_num}: {e}")
            raise

    def summarize_chapter(
        self, chapter_title: str, chapter_content: str, max_chars: int = 3000
    ) -> dict:
        """Extract structured summary from chapter content.

        Returns dict with keys: title, difficulty, reading_time, audience,
        learning_goals (list), concept_tags (list), summary_points (list)
        """
        prompt = f"""分析以下章节内容，提取结构化信息。

章节标题：{chapter_title}
内容：{chapter_content[:max_chars]}

请返回 JSON 格式（不要 markdown 代码块包裹）：
{{
    "cn_title": "中文描述性标题（格式：\"简洁主题：关键要点\"，如\"协议层：多协议统一映射\"，不超过25字）",
    "difficulty": "入门/中级/高级",
    "reading_time": "约XX分钟",
    "audience": "目标读者（10字内）",
    "learning_goals": ["目标1", "目标2", "目标3", "目标4"],
    "concept_tags": ["标签1", "标签2", "标签3", "标签4"],
    "card_points": ["要点1（15字内）", "要点2（15字内）", "要点3（15字内）"],
    "summary_points": ["要点1", "要点2", "要点3", "要点4", "要点5"]
}}"""

        try:
            response = self._client.chat.completions.create(
                model=self._model,
                messages=[
                    {"role": "system", "content": "你是一个严谨的 JSON 输出助手。"},
                    {"role": "user", "content": prompt},
                ],
                temperature=0.1,
                max_tokens=1000,
            )
            import json
            content = response.choices[0].message.content or "{}"
            content = content.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
            return json.loads(content)
        except Exception as e:
            logger.error(f"Chapter summary failed: {e}")
            return {
                "cn_title": "",
                "difficulty": "中级",
                "reading_time": "约25分钟",
                "audience": "技术读者",
                "learning_goals": ["理解核心概念", "掌握关键技术", "了解应用场景", "能够实践应用"],
                "concept_tags": ["待解析"],
                "card_points": ["核心概念", "关键技术", "实践应用"],
                "summary_points": ["本章内容待解析"],
            }


# Singleton
_client: LLMClient | None = None


def get_client() -> LLMClient:
    global _client
    if _client is None:
        _client = LLMClient()
    return _client
