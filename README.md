# AI + 微流控 信息咨询台（全栈本地 + GitHub Pages 双模版）

面向 **AI + 微流控 / 液滴 / 功能微颗粒 / 自驱动实验室** 的每日论文与行业情报工作台。
融合多源自动抓取、阅读优先原文展示、五维 AI 结构化精读、多篇横向对比、多渠道每日推送与 OPML 生态联动，**纯 Python 3.11 标准库零依赖运行**。

## 核心功能

1. **多源自动抓取（`fetcher.py`）**
   - **OpenAlex**：按主题精准检索 AI+微流控、微粒逆向设计、自驱动实验室/LNP 最新期刊论文（自动还原完整英文摘要、作者、期刊、DOI、开放 PDF 链接与引用数）。
   - **重点学者追踪**：自动追踪褚良银、潘大伟、骆广生等学者的微流控/微化工最新文献。
   - **PubMed**：生物医学微流控 + 机器学习论文及完整分段摘要。
   - **HuggingFace Daily Papers**：AI 圈每日精选论文（含内置 AI 摘要、arXiv PDF、开源代码仓链接）。
   - **期刊与热点 RSS**：*Chemical Engineering Journal*、*Green Chemical Engineering*、*arXiv Fluid Dynamics*、*arXiv AI4S*、*Nature*、*量子位* 等，且支持在界面内自由增删任意 RSS 源。
2. **阅读优先界面（`index.html`）**
   - 点击任意条目进入**全文阅读器**：展示 **AI 五维精读卡（TL;DR / 核心痛点 / 方法亮点 / 主要结论 / 研究启发 + 摘要中文精译）**、**完整原文摘要/纯净正文**、**原文网页 / PDF / 开源代码直达按钮**以及**个人精读批注区**。
   - 支持**一键抓取网页正文**、**单篇实时 AI 精读/翻译**、**勾选多篇文献一键生成横向对比表**（可复制/导出 Markdown）、**BibTeX（`.bib`）文献导出**、**OPML 2.0 订阅源导出**（可直接导入 Folo / FreshRSS 等阅读器）。
3. **每日自动更新（三轨合一）**
   - **手动即时刷新**：在网页右上角点“抓取更新”（快捷键 `R`），或双击 `立即抓取更新.bat`。
   - **本机每日定时**：双击 `安装每日定时任务.bat`，每天 08:30 自动静默抓取并推送（可用 `卸载每日定时任务.bat` 移除）。
   - **云端零成本托管**：将本目录推至 GitHub 仓库，在仓库 `Settings → Pages` 选择 `GitHub Actions`，每天北京时间 08:15 自动更新并发布网页。

## 快速开始

### 方式一：本机一键启动（推荐，功能最全）
1. 双击 **`启动咨询台.bat`**，自动启动本地服务并在浏览器打开 `http://127.0.0.1:8765/`。
2. 点击右上角 **⚙ 系统设置**：
   - **大模型 API**：选择 DeepSeek / 阿里百炼 / Gemini / OpenAI / 本机 Ollama，填入 API Key 并启用，即可使用单篇与定时 **AI 五维精读**及 **AI 多篇深度对比**。
   - **每日推送**：填入飞书 Webhook、企业微信 Webhook 或邮箱 SMTP，点击“立即测试发送”验证。
   - **RSS 订阅源**：管理自定义订阅并下载 `feeds.opml` 导入 Folo 等阅读器。
   > 所有密钥仅保存在本地 `config.local.json`（已加入 `.gitignore`），不会上传 GitHub。

### 方式二：GitHub Actions + GitHub Pages 零成本托管
将整个 `信息咨询台` 目录内容推到你的 GitHub 仓库后，在仓库 `Settings → Secrets and variables → Actions` 按需添加以下 Secrets 即可每日自动抓取、精读、推送并更新网页：
- `LLM_API_KEY`、`LLM_BASE_URL`（如 `https://api.deepseek.com/v1`）、`LLM_MODEL`（如 `deepseek-chat`）
- `FEISHU_WEBHOOK` / `WECOM_WEBHOOK`
- `SMTP_HOST`、`SMTP_PORT`、`SMTP_USER`、`SMTP_PASS`、`SMTP_TO`
