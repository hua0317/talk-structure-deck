---
name: talk-structure-deck
description: >-
  学术汇报内容组织，规划与核对分离：从固定案例材料（论文 PDF/研究材料、组织方模板或起始
  演示稿、听众/时长/页数约束）中提取研究主线，写成带逐字证据定位的 talk_plan.json（报告
  目标、听众画像、叙事页序、每页唯一主张、图表引用、演讲备注、问答预演），再由确定性
  脚本克隆组织方模板生成可编辑 PPTX（母版/版式/字体/页面尺寸保留，备答页与备注页齐
  全）、导出 PDF/PNG 渲染预览，最后由独立核对脚本做硬性门禁（证据逐字命中、图表编号
  存在、页上数字溯源、页数与计时匹配模板约束、备注不复读页面、问答准备充分、导出非
  空白）。适用于"把这篇论文组织成学术汇报""按模板做答辩/组会/评审 PPT""为汇报准备问
  答"等指令。Use for organizing research material into an audience-adapted,
  evidence-traceable, template-compliant editable slide deck with speaker notes,
  page-level evidence mapping, rendered previews and QA preparation, under a
  deterministic build-and-verify pipeline.
---

# 学术汇报内容组织（规划与核对分离）

## 用途与触发条件

当任务提供固定科研材料（论文 PDF/研究文本，可能含组织方模板 `.pptx/.potx`
或起始演示稿、图表文件）并要求把材料**组织成结构清楚、证据可追溯、可编辑
且符合模板要求的学术汇报**时使用本 Skill。核心方法：**先把汇报写成结构化
规划，再确定性渲染，最后机器核对**——页面上每个论断、每个数字、每条图表
引用都必须来自规划，规划里每条都必须带材料中的逐字证据；排版、备注、页脚
证据行、导出由脚本完成，核对由独立脚本完成，与生成分离。目标对应本题评分
的五件事：

- **报告目标可检查**：`goal` 是一句可判定达成与否的话（如"让评委认可方法
  新颖性"），据此确定页数分配与结论强度，不是"介绍本文工作"式空转。
- **听众适配**：`audience` 写明先验知识、关注点与预判质疑，决定背景铺垫
  比例与术语范围；组会重方法与进度，答辩重创新点与边界，评审重结论与
  证据强度（见 `docs/deck_spec.md` 的听众画像表）。
- **叙事顺序服务目标**：按 问题→方法→结果→结论 主骨架做取舍铺垫，不按
  论文目录逐节搬运；备答页放在最后且不计入正文页数（除非任务另有约定）。
- **每页唯一主张 + 证据可追溯**：每页一句可讲的结论（claim），标注证据
  强度（established/preliminary/inference/speculation），逐字引用定位到
  源材料的页码/章节/图表；页脚证据行由脚本自动生成，不手写。
- **问答准备成闭环**：预判机制、数据、对照、局限四类追问，每条给出回答
  要点与可翻到的页面（含备答页）。

## 输入与运行环境约定

- 案例输入：`/input/case.json` 与 `/input/task.md`；材料在 `/input/` 下
  （用脚本递归清点，不要凭文件名猜测内容——实际文件是事实依据）。约束
  （听众/时长/页数/语言/模板）先取自 case.json 结构化字段，再从 task.md
  文本兜底，两者冲突时以 case.json 为准并写入 `uncertainties`。
- 工作目录 `/app/work`；最终交付 `/app/output/result.json`（必须）及其
  引用的全部产物（PPTX、PDF/PNG 预览、规划、证据映射、核对与导出报告、
  修改记录）。
- 本 Skill 脚本位于 SKILL.md 同级 `scripts/`（评测平台上为
  `/skills/weekly-skill/`，下文记作 `$SK`）。脚本仅用 Python 3 标准库；
  解释器命令一律用 `python3`（若不存在再退回 `python`，先执行一次
  `python3 --version || python --version` 自检并把可用命令记入手顺）。
  PDF 文本按 pdftotext → PyMuPDF → pypdf 顺序探测；渲染导出按 soffice →
  unoconv →（PNG 再叠 pdftoppm → PyMuPDF）顺序探测，全部缺失时如实记录，
  不假装已导出。
- 预算约定：extract_case.py 会立即写一份诚实的 partial `result.json`；
  此后任何阶段失败都要让 `result.json` 反映真实状态。先完成"规划→建稿→
  导出→核对"单轮闭环，再改进细节。
- 模型预算参考（总额 64 次请求 / 900 秒）：读题与解析 ~2 次、规划填写
  3–6 次（含选读材料）、建稿/导出/核对 ~3 次、组装 ~1 次；至少留一半
  余量给核对未通过时的修复循环，不要在通读全文上消耗预算。

## 标准流程

### 0. 读题

读 `/input/task.md` 与 `/input/case.json`：记录 `case_id`、
`output_contract` 全部字段、听众、时长、页数、语言、模板/起始稿要求、
任务特别强调的取舍（如"突出方法创新""控制在评审关心的证据强度"）。任务
说明与材料冲突时以实际材料为准，冲突写入 `uncertainties`。

### 1. 解析案例（一条命令）

```bash
python3 $SK/scripts/extract_case.py --case /input/case.json --input /input \
    --outdir /app/work/parsed --output /app/output \
    --plan /app/work/talk_plan.json --answers /app/work/answers.json
```

`--output` 立即写诚实 stub `result.json`；`--plan`/`--answers` 预生成
骨架。先读 `/app/work/parsed/summary.json`：确认材料清单、各材料角色、
约束解析结果、模板信息与全部警告。产物：

- `fulltext_<n>.md`：每份来源的全文，含 `<!-- pN -->` 页码标记，证据
  定位以此为准。
- `captions.json`：图/表题注清单（Figure 2、Table 1…），图表引用只能
  从这里挑。
- `template_info.json`：模板的页面尺寸、主题字体、版式清单与既有页数；
  存在多个 pptx 时在规划中显式选定一个并说明理由。
- `constraints.json`：听众/时长/页数/语言解析结果。
- `digest.md`：自动提取的开篇、摘要/结论/局限/结果/方法等关键段与
  题注清单，每来源数千字符——规划主线先读它，不要直接打开全文。

### 2. 写汇报规划（建稿前必须完成，本 Skill 的核心）

**阅读策略（省预算且更稳）**：先读 `summary.json` + `digest.md` 形成
主线草稿（问题—方法—结果—局限）；只有当某页需要的细节不在 digest 中
时，才用 `find_quote.py --query` 定位到 `fulltext_*.md` 的对应页读上下
文。**绝不从头顺序通读全文**。**写证据前先用定位助手拿逐字候选**：

```bash
python3 $SK/scripts/find_quote.py --parsed /app/work/parsed \
    --query "关键词或短语"        # 返回逐字片段 + 页码定位
python3 $SK/scripts/find_quote.py --parsed /app/work/parsed \
    --verify "准备写入的引文"     # 退出码 0 = 逐字命中
```

quote 一律从 find_quote 的输出中选取，凭记忆写的引文是核对失败的首要
原因。**更省心的写法**：evidence 只给 `query`（一个你确信在原文中逐字
出现的短短语，≥8 字符）而不给 `quote`，写完后跑一次解析把 query 换成
逐字片段：

```bash
python3 $SK/scripts/resolve_quotes.py --plan /app/work/talk_plan.json \
    --parsed /app/work/parsed
```

解析脚本把每条 `query` 换成原文中真实出现的逐字片段并补上 `locator`
（页码），原始 query 保留在 `resolved_from_query` 字段以便复核。两种
写法都允许：有把握就贴 `quote`（来自 find_quote 输出），没把握就给
`query` 让脚本兜底。

按 `/app/work/talk_plan.json` 骨架填写（schema 与全部字段约定见
`docs/deck_spec.md`；页序骨架可直接从
`templates/narrative_patterns.md` 选一套按规定页数裁剪；每页内容质量
对照 `docs/deck_spec.md` §9 的弱 vs 强示例，写完按 §9.1 朗读自查）。
规划较大时分两步写：先写 goal/audience/constraints 与全部正文页，再
写备答页与 qa[]，避免单次输出截断。要点：

- `goal`：一句可检查的目标句；`report_type`：组会/答辩/评审/其他。
- `audience`：`profile`/`prior_knowledge`/`concerns[]`/
  `terminology_scope`；concerns 直接喂给问答预演。
- `constraints`：核对 extract 结果并修正；`slide_count_includes_backup`
  默认 false（备答页不计入规定页数），任务明确"含备答共 N 页"时改 true。
- `pages[]`：每页七要素——`role`（受控词表）、`title`、**`claim`（唯一
  主张，一句话，≤160 字符）**、`body[]`（≤6 条、每条 ≤120 字符）、
  `figure_refs[]`（只能引用 captions.json 中存在的编号）、`evidence[]`
  （每条 `{source_file, locator, quote|query, strength}`，**quote 为来源
  全文中的逐字片段、query 为会在原文中逐字出现的短短语**——核对脚本做
  逐字命中，两者都找不到即 error）、`notes`（讲法而非页面复述：怎么
  开场、在哪停顿、强调什么、怎么翻页）、`time_sec`。
- 叙事取舍写进 `body`/`notes` 时遵守结论强度匹配：材料是初步结果就用
  "初步表明"，不升级；材料未给出的数字、结论、比较一律不上页。
- `qa[]`：≥3 条实质问答（覆盖机制、数据、对照、局限），每条
  `question`/`answer_points[]`/`slide_ref`（指向 pages 的 id 或
  "backup"）；需要的细节放备答页。
- 可选 `image`：材料提供了图文件（PNG/JPG）且该页要讲它时，给
  `{"path": "<绝对路径>", "caption": "..."}`，脚本按原比例嵌入；未提供
  图文件时不得编造图片，用图表占位框 + figure_refs。

**一页的合格写法（合成示例，直接照这个粒度）**——这是"一页一个可讲的
结论 + 可追溯证据 + 可讲的备注"的最小模板：

```json
{"id": "p04", "role": "result",
 "title": "Yield", "claim": "Yield rises five-fold, to 18.2 mg/L.",
 "body": ["Yield rises from 3.5 to 18.2 mg/L across three independent "
          "preparations (Table 1)."],
 "figure_refs": ["Table 1"],
 "evidence": [{"source_file": "fulltext_1.md",
               "query": "Yield rises from 3.5 to 18.2", "strength": "established"}],
 "notes": "先报结果再指 Table 1；被问显著性时翻备答页 p08；此页 2:00。",
 "time_sec": 120}
```

对照此模板自查：claim 能否脱稿一句话讲出？body 每条能否指到论文某页？
notes 是否写清了"怎么讲、何时停、被问去哪"？

### 2.5 先验规划（便宜的关键一步）

```bash
python3 $SK/scripts/check_deck.py --plan /app/work/talk_plan.json \
    --parsed /app/work/parsed --deck-dir /app/work/deck \
    --plan-only --outdir /app/work/check_plan
```

`--plan-only` 只验 schema/约束/叙事/证据/QA 五组，**退出码 0 才允许
进入建稿**——证据不逐字、页数/计时不符、主线乱序、QA 不足都在这一步
拦住，修复不用付出建稿与导出的代价。

### 3. 建稿与导出（各一条命令，可重复）

```bash
python3 $SK/scripts/build_deck.py --plan /app/work/talk_plan.json \
    --parsed /app/work/parsed --outdir /app/work/deck
python3 $SK/scripts/export_deck.py --deck /app/work/deck/deck.pptx \
    --outdir /app/work/deck --formats pdf,png
```

`build_deck.py` 确定性地产出：

- `deck.pptx`：可编辑演示文件。有模板/起始稿时走克隆模式——母版、
  版式、主题字体、页面尺寸保留，原稿备份为 `original_deck_backup.pptx`；
  无模板时生成干净默认 16:9 稿并记录。每页含标题框、主张横幅、正文
  要点、图表区、自动生成的证据页脚、页码与计时；备注写进真实
  notesSlide（含页码与计时标记）。图表区按三级回退处理：材料提供的
  图文件按原比例嵌入 → 无图文件但有 figure_refs 时自动用 pdftoppm/
  PyMuPDF 把**被引用图表所在的论文原页快照**嵌入（注明来源页，溯源
  精确）→ 快照不可用时才用图表占位框。快照可在 plan 的
  `options.snapshot_figures: false` 关闭。
- `deck_manifest.json`：页↔slide 部件映射（核对与复核共用）。
- `evidence_map.json`：**页级证据映射交付物**（每页主张→逐字证据/定位/
  图表引用，外加 QA 预演）。
- `change_records.json`：模式、替换页数、字体与版式选择、备份位置——
  冻结它即冻结重复运行一致性：同一 plan 重跑必须产出相同页面集合。

`export_deck.py` 按探测链导出 PDF 与逐页 PNG，写 `export_report.json`
（每种格式：工具、页数、逐页像素检查、成功与否；空白页会被第 4 步判
error）。探测链全失败时如实记录失败原因，**不得**把 PPTX 改名冒充
PDF/PNG。

### 4. 机器核对（必须通过，硬性门禁）

```bash
python3 $SK/scripts/check_deck.py --plan /app/work/talk_plan.json \
    --parsed /app/work/parsed --deck-dir /app/work/deck \
    --export-report /app/work/deck/export_report.json \
    --outdir /app/work/check
```

核对项（error / warning 两级，**存在任何 error 时退出码为 1**）：

- **schema**：受控词表（role/strength）、页 id 唯一、恰好一页 title、
  goal 与 audience.profile 非空、evidence 字段齐备。
- **constraints**：页数与 case 要求一致（备答页口径见
  `slide_count_includes_backup`）；页计时总和在时长的 85%–110%。
- **narrative**：problem/gap、method、result、conclusion 四类主线角色
  齐全且顺序正确；备答页只在末尾；每页唯一 claim；备注 ≥30 字符且不与
  正文复读。
- **evidence**：每条 quote 在声明来源全文中逐字命中（空白归一化后）；
  每个 figure_ref 在题注清单中存在；**页面上每个数字都能在语料或案例
  约束中找到**。
- **qa**：≥3 条实质问答，slide_ref 指向存在的页面。
- **deck**：PPTX 可解析、slide/notes 数与规划一致、页面尺寸与模板一致、
  字体在模板主题或已声明回退内。
- **exports**：PDF/PNG 导出真实存在、页数匹配、无空白页。

**门禁规则：`status: pass`（退出码 0）才允许把结果写入 `result.json`
的 `result` 字段并复制到 `/app/output/`。** 未通过：修复后重跑
build_deck → export_deck → check_deck；**同一 error 修复两轮仍未消除
时停止装饰性修复**，`result.json` 保持 `status: partial`，在
`uncertainties` 如实列出剩余 errors，绝不把未通过核对的稿子当作正式
结果。导出工具链整体缺失属于环境限制：保留 error 记录、status 记
partial、uncertainties 说明。

warning 与 error 不同：warning 是内容质量的改进建议（备注缺讲法动词、
QA 无数字无页码、claim 措辞空洞、正文页无证据等），**不阻止通过**。
error 全清、只剩 warning 时即可交付，时间充裕再按 warning 打磨，不要
为消除 warning 而耗尽预算。

### 4.5 重复运行一致性（可靠性要求）

同一案例多次运行必须产出**相同的页面集合、主张集合与证据集合**：以
talk_plan.json 为唯一事实来源，渲染阶段不得新增内容；以 check_report 的
`stats`（页数/备答页数/证据条目与命中数/QA 数/总计时）为一致性指纹，
两次运行必须一致。可随时用 `python3 $SK/scripts/selfcheck.py` 复跑内置
合成回归题集（正例 + 14 类负例 + 模板克隆路径，退出码正确），确认渲染
与核对脚本本身行为稳定。

### 5. 组装结果

在 `/app/work/answers.json` 骨架上填充 `result`。契约字段名以
`/input/case.json` 的 `output_contract` 为准；**顶层 `evidence` /
`sources` / `change_log` 不必手填**——build_result.py 会从
materials.json / evidence_map.json / change_records.json 确定性回填
（`--work` 指向 /app/work），避免漏填导致 result.json 出现空壳。常见
映射：

- 可编辑演示文件类字段（如 editable_deck）：说明 deck.pptx 的结构（页数、
  模板来源、备注与备答页），文件本体用 `--include` 随附；
- 页级证据映射类字段（如 page_evidence_map）：
  `"@file:/app/work/deck/evidence_map.json"`；
- 渲染与版本记录类字段（如 render_record）：
  `"@file:/app/work/deck/export_report.json"`，并在说明里给出字体/模板
  与修改记录位置（change_records.json）；
- 问答准备类字段（如 qa_prep）：来自 plan.qa，可 `@file:` 引用
  talk_plan.json；
- 合规/核对类字段：`"@file:/app/work/check/check_report.json"`；
- 异常类字段：异常/限制列表（材料缺失、无法判断、导出降级等；无则 `[]`），
  与 `uncertainties` 保持一致。

**长文本不要手工嵌进 JSON**，用 `@file:` 引用由脚本内联：

```bash
python3 $SK/scripts/build_result.py --case /input/case.json \
    --answers /app/work/answers.json --outdir /app/output \
    --work /app/work \
    --include /app/work/deck/deck.pptx \
    --include /app/work/deck/deck.pdf \
    --include "/app/work/deck/page-*.png" \
    --include /app/work/talk_plan.json \
    --include /app/work/deck/evidence_map.json \
    --include /app/work/check/check_report.json \
    --include /app/work/deck/export_report.json \
    --include /app/work/deck/change_records.json
```

契约字段会同时写入 result.json 顶层与 `result` 对象；`--include` 支持
glob（逐页 PNG 预览必须入包，缺失时检查清单最后一项会拦下）。**status
无需手填**：build_result 从 check_report.json 自动判定（核对通过含导出
→ success；有剩余 error → partial 并列出）；手工设置的 failed/refused
会被保留。最后按 `templates/checklist.md` 逐项自查。

## 异常处置

- **论文缺图或只有低清位图**：不编造图片。回退顺序：材料图原比例嵌入
  （宽度 <800px 时 build_deck 自动记低清警告）→ 被引用图表所在论文页
  快照（自动）→ 图表占位框 + figure_refs；低清情况写入
  `uncertainties`。
- **公式或符号丢失**（PDF 抽取后公式变乱码）：extract_case 会在
  summary.json 的 `symbol_loss` 标记；页面上**一律不转写公式**，改用
  "式（3)，见原文 p.M"式引用，关键公式页用页面字段 `snapshot_page`
  嵌入原页快照；含替换字符（U+FFFD）的页面无法通过核对。
- **扫描版 PDF 无文本层**：extract_case 会警告；用环境提供的 ocr-tool
  补齐文本后在 uncertainties 记录来源，仍走逐字核对。
- **模板与内容冲突**（如模板块放不下要点）：压缩要点到 ≤6 条并缩短
  措辞，不改模板母版；冲突写入 `uncertainties`。
- **字体缺失**：建稿时按 fc-list 探测回退链选择已安装字体并记录在
  change_records；模板模式下字体继承模板主题。
- **导出失败/超时**：记录探测链每步结果；全部失败时交付 PPTX +
  export_report（含失败原因），status 记 partial。
- **材料信息与任务要求矛盾**（如任务要求讲某个材料中没有的结果）：以
  材料为准，不迎合错误要求，冲突写入 `uncertainties`。
- **预算紧张**：优先级 (1) extract_case + stub result，(2) 规划主线页与
  证据，(3) build/export/check 闭环，(4) QA 细化与复核清单。

## 本 Skill 不做什么

- 不做论文精读代工：不重新推导结论、不补做实验、不生产新材料图。
- 不生成材料之外的论断、数字、图表编号；不把初步结果升级为确定结论；
  不把未通过核对的稿子记为成功。
- 不替换讲者判断：叙事取舍给出建议与依据，最终口径以讲者确认为准
  （`human_confirm`）。
- 不含任何预制答案；每次运行只处理当次案例实际提供的材料。

## 文件清单

- `scripts/extract_case.py`：案例清点 + 来源全文/题注/模板信息提取 +
  约束解析 + stub result.json + 规划骨架。
- `scripts/find_quote.py`：证据定位助手（逐字候选检索 + 引文命中验证）。
- `scripts/resolve_quotes.py`：把 evidence 的 `query` 短短语解析为逐字
  `quote` + `locator`（消除手工转写引文的失败率）。
- `scripts/build_deck.py`：talk_plan.json → 模板克隆/默认建稿 → 可编辑
  PPTX（主张横幅、图表占位/嵌入、证据页脚、真实备注页、备答页）。
- `scripts/export_deck.py`：PPTX → PDF → 逐页 PNG 探测链导出（soffice →
  unoconv；pdftoppm → PyMuPDF），写 export_report.json（含像素检查）。
- `scripts/check_deck.py`：硬性门禁核对（schema/约束/叙事/证据/QA/稿件/
  导出七组），error 时退出码为 1。
- `scripts/selfcheck.py`：内置合成回归题集（正例 + 12 类负例 + 模板克隆
  路径 + 重复运行指纹）。
- `scripts/build_result.py`：按 output_contract 组装 result.json（契约
  字段同时写入顶层与 result 对象）。
- `scripts/pixels.py`：导出 PNG 像素检查（Pillow → matplotlib → 纯标准
  库 PNG 解码）。
- `scripts/common.py`：JSON/文本读写工具。
- `templates/talk_plan.json`、`templates/checklist.md`：规划骨架示例与
  交稿自查清单。
- `templates/narrative_patterns.md`：四套听众场景的页级叙事模板（答辩/
  组会/评审/跨领域），可复用。
- `examples/gold_standard_page.md`：页级金标准（八项可检查标准 + 合成
  示例页，已标注为示例）。
- `docs/deck_spec.md`：规划规范（字段 schema、受控词表、听众画像、叙事
  模式、页面元素、时间与页数规则）。
- `docs/failure_analysis.md`：基础 Agent 在本题上的高频失败模式、对策与
  回归题集。
- `docs/case_walkthrough.md`：端到端合成走查案例（教学示意，含复核者
  独立验证方法）。
- `examples/minimal_example.md`：最小调用示例（示意输出，非正式案例
  结果）。
- `README.md`：使用与方法说明（依赖、调用步骤、适用范围、限制）。
