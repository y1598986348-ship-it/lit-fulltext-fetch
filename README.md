# lit-fulltext-fetch

一个**通用、跨平台、开箱即用的学术论文全文文本提取 Skill**（支持 Claude Code / Antigravity / Codex / Cursor 等所有遵循 `SKILL.md` 规范的 AI Agent）。

它提供两条轻量级路线，把你明确列出的文献清单转化为可读、可检索的纯文本（`.txt`），方便后续精读或入库（如搭配 [obsidian-llm-wiki](https://github.com/) 使用）：

## 核心功能与质量门槛（Quality Gate）

- **质量筛选与真伪核验**：内置默认质量门槛指南——优先**近 5 年**、**中文核心（北大核心/CSSCI/CSCD/权威学会刊）与英文主流同行评审（PubMed/SCI/SSCI）**、按证据等级排序，并强制通过 DOI / OpenAlex / 期刊官网核验真伪，杜绝假文献与水刊。
- **中文文献（合法已登录会话）**：通过独立调试 Profile 的 Chromium 系浏览器（Edge / Chrome），利用 CDP 在「HTML 阅读」页提取全文文本（不额外消耗 PDF/CAJ 下载配额）。
- **英文文献（开放获取 OA）**：按 DOI 调用 **OpenAlex API** 校验元数据与开放获取链接（支持 `--min-year` / `--min-cited` 自动门槛，校验 `%PDF-` 文件头），失败后自动回退至 **Europe PMC** 获取 `fullTextXML`。
- **统一文本提纯**：将已下载的 PDF / XML / HTML 统一提取并清洗为 UTF-8 纯文本。

## 合规与边界声明

- 仅用于**开放获取（OA）文献**及**用户自身已合法登录的机构/个人访问权限**。
- **不绕过**付费墙、订阅限制、人机验证或反爬挑战；无法获取的文献将如实标记为 `NO_OA` / `NO_HTML` / `FAIL`。
- 仅抓取用户明确指定的文献清单，请遵守各平台服务条款与合理请求速率限制。

## 目录结构

```text
lit-fulltext-fetch/
├── README.md
├── LICENSE
├── .gitignore
├── pyproject.toml
├── requirements.txt
├── SKILL.md
├── examples/
│   ├── titles.example.json
│   └── dois.example.json
└── scripts/
    ├── cnki_html_reader.py
    ├── oa_en_fetch.py
    └── extract_text.py
```

## 安装

### 1. 安装 Skill 到你的 Agent

```bash
git clone https://github.com/y1598986348-ship-it/lit-fulltext-fetch.git
```

复制到对应技能目录即可（例如 `~/.agents/skills/lit-fulltext-fetch` 或 `~/.claude/skills/lit-fulltext-fetch`）。

### 2. 安装 Python 依赖

```bash
# 推荐：uv
uv sync

# 或使用 pip
pip install -r requirements.txt
```

## 快速上手

### A. 英文开放获取文献（无需登录）

准备 `dois.json`（参考 [`examples/dois.example.json`](examples/dois.example.json)），运行：

```bash
python scripts/oa_en_fetch.py examples/dois.example.json --out en_out --email you@example.org --min-year 2021
```

常用参数：
- `--email`：传递给 OpenAlex API 的联系邮箱（Polite Pool）
- `--min-year`：可选年份下限（如 `2021`），低于该年份自动标记 `SKIP_QUALITY`
- `--min-cited`：可选最低被引数过滤
- `--skip-existing`：跳过已成功提取（`>2000` 字符）的同名文件
- `--insecure`：仅在特殊代理/证书环境下跳过 TLS 校验（默认开启校验）

### B. 中文文献（通过已登录的浏览器 HTML 阅读页）

1. 使用**独立调试 Profile** 启动 Edge 或 Chrome（现代浏览器默认 Profile 会拒绝开启远程调试端口）：
   - **Windows (PowerShell)**:
     ```powershell
     msedge.exe --remote-debugging-port=9222 --user-data-dir="$env:USERPROFILE\.browser-debug-profile"
     ```
   - **macOS**:
     ```bash
     /Applications/Google\ Chrome.app/Contents/MacOS/Google\ Chrome --remote-debugging-port=9222 --user-data-dir="$HOME/.browser-debug-profile"
     ```
   - **Linux**:
     ```bash
     google-chrome --remote-debugging-port=9222 --user-data-dir="$HOME/.browser-debug-profile"
     ```
2. 在该浏览器窗口中手动登录一次你的合法机构/个人账号（登录态会持久保存在该独立 Profile 中）。
3. 准备 `titles.json`（参考 [`examples/titles.example.json`](examples/titles.example.json)），运行：

```bash
python scripts/cnki_html_reader.py examples/titles.example.json --out cnki_out --cdp http://127.0.0.1:9222
```

### C. 统一提取已下载文件为纯文本

如果你已手动下载了一批 `.pdf` / `.xml` / `.html` 文件：

```bash
python scripts/extract_text.py ./downloads --out ./texts --min-chars 3000
```

## License

[MIT](./LICENSE)
