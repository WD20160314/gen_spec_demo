# Gen Spec Demo — 技术规范 PDF → HTML 讲解文档生成器

将技术规范 PDF 自动转换为结构化 HTML 章节讲解文档的工具。基于 LLM（DeepSeek/OpenAI 兼容 API）分析 PDF 内容，
生成包含导读区、架构图、对比表、小结、自测题的完整自学教程。

## 架构概览

```
┌──────────────────────────────────────────────────────────────┐
│                     CLI 命令行入口 (src/main.py)               │
│  📄 extract  │  📋 toc  │  📖 generate  │  🏗️ index  │  🚀 all │
└──────────────────────────┬───────────────────────────────────┘
                           │
┌──────────────────────────▼───────────────────────────────────┐
│                     PDF 解析层 (src/pdf/)                      │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────────┐    │
│  │ pdf_extractor │  │ toc_parser   │  │ chapter_splitter │    │
│  │ (pdfplumber)  │  │ (目录识别)    │  │ (章节边界切分)   │    │
│  └──────────────┘  └──────────────┘  └──────────────────┘    │
└──────────────────────────┬───────────────────────────────────┘
                           │
┌──────────────────────────▼───────────────────────────────────┐
│                     LLM 层 (src/llm/)                         │
│  ┌──────────────────────────────────────────────────────┐    │
│  │  DeepSeek V4 / GPT-4o / Claude (OpenAI-compatible API)│    │
│  │  → 章节内容生成  → TOC 结构化  → 知识点提取          │    │
│  └──────────────────────────────────────────────────────┘    │
└──────────────────────────┬───────────────────────────────────┘
                           │
┌──────────────────────────▼───────────────────────────────────┐
│                     HTML 生成层 (src/generator/)              │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────────┐    │
│  │ chapter_gen   │  │ index_gen    │  │ template_render  │    │
│  │ (章节 HTML)   │  │ (目录 HTML)  │  │ (Jinja2 模板)   │    │
│  └──────────────┘  └──────────────┘  └──────────────────┘    │
└──────────────────────────┬───────────────────────────────────┘
                           │
                           ▼
                    ┌──────────────┐
                    │  output/     │
                    │  ├── index.html
                    │  ├── 01.html │
                    │  ├── 02.html │
                    │  └── ...     │
                    └──────────────┘
```

## 快速开始

### 环境要求

- Python 3.10+
- DeepSeek API Key（或任何 OpenAI 兼容 API）

### 1. 环境准备

**Windows**
```bat
setup.bat
.venv\Scripts\activate.bat
```

**Linux / macOS**
```bash
bash setup.sh
source .venv/bin/activate
```

### 2. 配置 API

编辑 `.env`，填入你的 API Key：

```bash
LLM_BASE_URL=https://api.deepseek.com/v1
LLM_API_KEY=sk-your-real-api-key
LLM_MODEL=deepseek-chat
```

### 3. 一键生成

```bash
python -m src.main all path/to/spec.pdf -o output/my_spec
```

### 4. 分步操作

```bash
# 提取 PDF 全文
python -m src.main extract path/to/spec.pdf -o spec.txt

# 识别目录和章节边界
python -m src.main toc spec.txt --json chapters.json

# 生成所有章节 HTML
python -m src.main generate spec.txt -c chapters.json -o output/my_spec

# 生成目录页
python -m src.main index spec.txt -o output/my_spec
```

## 文件结构

```
gen_spec_demo/
├── README.md
├── requirements.txt
├── setup.sh                         # Linux/macOS 安装脚本
├── setup.bat                        # Windows 安装脚本
├── .env.example
├── src/
│   ├── __init__.py
│   ├── main.py                       # CLI 入口
│   ├── config/
│   │   ├── __init__.py
│   │   └── settings.py               # 配置管理 (.env → pydantic)
│   ├── llm/
│   │   ├── __init__.py
│   │   └── client.py                 # OpenAI-compatible LLM 客户端
│   ├── pdf/
│   │   ├── __init__.py
│   │   ├── extractor.py              # PDF 文本提取 (pdfplumber)
│   │   ├── toc_parser.py             # TOC 章节结构解析
│   │   └── chapter_splitter.py       # 按章节切分全文
│   ├── generator/
│   │   ├── __init__.py
│   │   ├── chapter_generator.py      # LLM 驱动章节内容生成
│   │   └── index_generator.py        # 目录页生成
│   └── templates/
│       ├── chapter_template.html      # 章节 HTML 模板
│       └── index_template.html        # 目录页 HTML 模板
├── data/                              # 测试用 PDF
└── output/                            # 生成输出
```

## Prompt 定制

章节内容质量核心取决于 Prompt。Prompt 定义在 `src/generator/chapter_generator.py` 中。

### 调整内容深度

```python
# chapter_generator.py 中修改
SYSTEM_PROMPT = """你是一位资深技术文档撰写专家。
每个 h3 小节至少包含 3 段内容详实的段落..."""

# 修改段落数要求控制输出密度
```

### 自定义模板样式

编辑 `src/templates/chapter_template.html`，修改 CSS 变量：
```css
:root {
  --primary: #6366f1;   /* 主色调 */
  --accent: #7c3aed;    /* 强调色 */
}
```

可选主题预设：
- `#6366f1` (Purple) — 硬件/协议规范
- `#4db8a4` (Teal) — 软件/编程
- `#3b82f6` (Blue) — 系统架构

## 依赖

```
pdfplumber>=0.11.0
openai>=1.50.0
pydantic>=2.0.0
python-dotenv>=1.0.0
tiktoken>=0.7.0
```

## License

MIT
