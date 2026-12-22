---
name: lit-fulltext-fetch
description: Screen candidate academic papers against configurable quality gates (recency, core journals, evidence hierarchy, DOI verification), fetch readable full texts lawfully from OpenAlex/Europe PMC (English OA) and authorized Chromium browser sessions (HTML reader via CDP for Chinese literature), and extract clean UTF-8 text from PDF/XML/HTML. Use when users ask to find verified high-quality papers, batch-fetch full texts, or prepare papers for deep reading and Obsidian/LLM-Wiki ingestion.
version: 1.1.0
license: MIT
metadata:
  tags: [papers, fulltext, openalex, europepmc, cdp, cnki, literature-review]
---

# 论文全文获取（OpenAlex/Europe PMC OA + 授权浏览器 HTML 阅读）

将用户**明确列出的文献清单**转换为可读、可检索的 UTF-8 纯文本（`.txt`），供文献精读、综述写作或双层知识库（`raw/papers/`）归档。

## 路线总览

```text
0. 质量门槛筛选与真伪核验（默认近 5 年 + 核心/主流期刊 + DOI/官网核验）
      ↓
英文（DOI）  → OpenAlex 查 OA（可选 --min-year / --min-cited）→ 下载 PDF（校验 %PDF-）→ 失败回退 Europe PMC fullTextXML
中文（题名） → 用户已登录的独立调试浏览器（CDP）→ 详情页真实点击「HTML阅读」→ 提取正文
已有文件     → scripts/extract_text.py（PDF / XML / HTML → 统一清洗为 UTF-8 .txt）
```

## 0. 文献质量门槛与真伪核验（Quality Gate，必做）

在抓取全文前，先按以下默认标准筛选候选文献（用户有明确要求时按用户指定范围覆盖）：

1. **年份窗口**：默认优先**近 5 年**发表的文献；仅对领域奠基性文献、权威指南或国际共识显式豁免并标注原因。英文脚本支持 `--min-year YYYY` 自动过滤。
2. **期刊质量门槛**：
   - **中文文献**：优先 **北大核心 / CSSCI / CSCD / 权威学会核心期刊**；警惕并剔除在国际索引（如 OpenAlex）中混入的低质中文掠夺性/水刊。
   - **英文文献**：优先 **PubMed / SCI / SSCI** 收录的主流同行评审期刊；过滤无 DOI、无卷期页或明显缺乏审稿记录的条目；可选 `--min-cited N` 筛选高影响文献。
3. **证据等级优先级**：Meta 分析 / 系统评价 > 随机对照试验（RCT）> 大样本前瞻性队列 > 普通横断面调查 > 叙事性综述。
4. **真伪核验红线（防 AI 幻觉假文献）**：所有进入抓取清单的论文必须先通过 **DOI / OpenAlex / CrossRef / 期刊官网** 确认真实存在且标题与年份匹配，未核验通过者不得入库。

## 合规与边界（必须遵守）

- 仅处理**用户明确提供的清单**，禁止批量无差别抓取。
- 仅使用**开放获取（OA）**接口与**用户本人已合法登录的浏览器会话**。
- **不绕过**付费墙、订阅权限、人机验证或反爬挑战；遇到限制如实标记 `NO_OA` / `NO_HTML` / `FAIL`。
- 若用户明确要求 PDF 原件，只交付经 `%PDF-` 文件头校验的真 PDF。

## 1. 英文文献（OA / PMC，无需登录）

```bash
python scripts/oa_en_fetch.py dois.json --out en_out --email you@example.org --min-year 2021 --skip-existing
```

- 输入格式见 `examples/dois.example.json`（支持纯 DOI 字符串数组，或 `{doi, name}` 对象数组）。
- 先查 `https://api.openalex.org/works/doi:{doi}` 获取 `publication_year`、`cited_by_count`、`journal`、`best_oa_location.pdf_url` / `oa_url`。
- 指定 `--min-year` 或 `--min-cited` 时，未达标文献自动跳过并标记 `SKIP_QUALITY`（记录至 `result.json`）。
- **校验 `%PDF-` 头**：许多 2–6 KB 的所谓 PDF 响应其实是拦截/挑战 HTML 页。
- 若 PDF 不可用，自动查询 Europe PMC API 获取 `PMCID` 并拉取 `fullTextXML`（遇 503 自动退避重试）。
- 若浏览器打开英文页被自动翻译成中文，可先用 `Emulation.setLocaleOverride({locale: 'en-US'})` + reload，或通过同源 `fetch(location.href)` 取原始 HTML。

## 2. 中文文献（已登录浏览器 HTML 阅读页）

前置条件：
1. 使用独立 Profile 启动 Edge/Chrome（默认 Profile 会拒绝远程调试端口）：
   - Windows: `msedge.exe --remote-debugging-port=9222 --user-data-dir="$env:USERPROFILE\.browser-debug-profile"`
   - macOS/Linux: `google-chrome --remote-debugging-port=9222 --user-data-dir="$HOME/.browser-debug-profile"`
2. 用户在该浏览器窗口中**手动登录一次**（登录态持久保存在独立 Profile；不要复制默认 Profile 的 Cookies，现代浏览器启用了 App-Bound 加密）。

运行：

```bash
python scripts/cnki_html_reader.py titles.json --out cnki_out --cdp http://127.0.0.1:9222 --skip-existing
```

### 关键实操避坑

| 现象 | 原因 | 解法 |
|---|---|---|
| `a.click()` 无反应 | 需真实用户手势 | 使用 `Input.dispatchMouseEvent`（`mouseMoved` → `mousePressed` → `mouseReleased`） |
| `window.open()` 被拦 | 弹窗拦截策略 | 同上，在详情页触发真实点击 |
| 直接 navigate 到阅读链接报错 | 校验 Referer | 只能在详情页内点击打开 |
| 点击坐标无反应 | 元素在视口外 | 点击前先执行 `scrollIntoView({block: 'center'})` |
| 找不到新开的阅读页 Tab | 阅读页 URL 可能不含主站检索域名 | 过滤条件使用 `"reader" in url` |
| 下一篇报 Session 丢失 | 关闭阅读页影响了会话 | 每篇独立新建/关闭 WebSocket 连接 |
| 无「HTML阅读」按钮 | 该刊仅提供 CAJ/PDF | 标记 `NO_HTML`，改走期刊官网或留待人工下载 |

## 3. 统一文本提取

```bash
python scripts/extract_text.py <src_dir> --out <out_dir> --min-chars 3000
```

- 同名多格式按 `.pdf > .xml > .html > .htm > .txt` 优先选取。
- 过滤 `<script>/<style>` 标签、还原 HTML 实体、清理多余空行并统一 UTF-8 LF 输出。
- 提取字符数低于阈值（默认 3000）的视为疑似拦截页并跳过。

## 4. 验收与归档建议

- 成功判据：存在 `> 2000` 字符的 UTF-8 `.txt` 文件，且首段包含论文标题或摘要。
- 搭配双层 LLM-Wiki 知识库使用时，建议将原文归档至 `raw/papers/`（只读备份），清洗后的阅读版按需存入 `wiki/04-原文归档/`（或 `wiki/04-Fulltexts/`）。
