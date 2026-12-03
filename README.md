# talk-structure-deck：学术汇报内容组织 Skill

把固定论文/研究材料组织成**结构清楚、证据可追溯、可编辑且符合模板要求**
的学术汇报产物：可编辑 PPTX（含演讲备注与备答页）、页级证据映射、
PDF/PNG 渲染预览与全链路留痕。

方法：**规划与核对分离**。Agent 只负责把材料读成结构化汇报规划
（talk_plan.json，每条主张带逐字证据）；排版建稿、导出渲染由确定性脚本
完成；独立核对脚本做硬性门禁，未通过不交付。图表区三级回退：材料图文件
原比例嵌入 → 被引用图表所在论文原页快照（pdftoppm/PyMuPDF，注明来源页）
→ 图表占位框。

## 依赖

- Python 3.8+，仅用标准库（必需）。
- PDF 文本探测链：pdftotext → PyMuPDF → pypdf（任一可用即可）。
- 渲染导出探测链：soffice/libreoffice → unoconv；PNG 光栅化 pdftoppm →
  PyMuPDF。全部缺失时流程仍产出 PPTX 与诚实失败记录（status=partial）。
- 字体探测：fc-list（可选；缺失时回退默认字体并记录）。
- 评测环境（Harbor DeepSeek Harness）预装清单见 environment/resources.yaml
  （office-renderer、pdf-text-tool、pdf-render-tool、ocr-tool、
  font-discovery 等），本 Skill 的探测链与之对应。

## 快速开始

```bash
# 0) 自测（可选，10 秒内）
python3 scripts/selfcheck.py

# 1) 解析案例（立即写诚实 partial result.json）
python3 scripts/extract_case.py --case /input/case.json --input /input \
    --outdir /app/work/parsed --output /app/output \
    --plan /app/work/talk_plan.json --answers /app/work/answers.json

# 2) 按 docs/deck_spec.md 填写 /app/work/talk_plan.json（Agent 的核心工作；
#    证据用 find_quote.py 定位逐字候选，写完后先 --plan-only 验规划）

# 3) 建稿 → 导出 → 核对
python3 scripts/build_deck.py --plan /app/work/talk_plan.json \
    --parsed /app/work/parsed --outdir /app/work/deck
python3 scripts/export_deck.py --deck /app/work/deck/deck.pptx \
    --outdir /app/work/deck --formats pdf,png
python3 scripts/check_deck.py --plan /app/work/talk_plan.json \
    --parsed /app/work/parsed --deck-dir /app/work/deck \
    --export-report /app/work/deck/export_report.json \
    --outdir /app/work/check    # 退出码 0 才允许交付

# 4) 组装 result.json
python3 scripts/build_result.py --case /input/case.json \
    --answers /app/work/answers.json --outdir /app/output \
    --include /app/work/deck/deck.pptx --include /app/work/deck/deck.pdf \
    --include /app/work/talk_plan.json \
    --include /app/work/deck/evidence_map.json \
    --include /app/work/check/check_report.json \
    --include /app/work/deck/export_report.json \
    --include /app/work/deck/change_records.json
```

## 输入 / 输出

- 输入：`/input/case.json`（case_id、output_contract、听众/时长/页数等
  约束）、`/input/task.md`、材料文件（论文 PDF/文本，可选模板 .pptx/.potx、
  起始稿、图文件、数据表）。
- 输出：`/app/output/result.json`（含 output_contract 全部字段、case_id、
  status、sources、uncertainties、change_log）+ 随附产物：deck.pptx、
  deck.pdf、page-*.png、talk_plan.json、evidence_map.json、
  check_report.json、export_report.json、change_records.json。

## 适用范围与限制

- 适用：论文/研究材料 → 组会、答辩、评审、seminar 等学术汇报的页面组织
  与交付；有或无组织方模板；中/英文。
- 不适用：论文精读代工（重新推导结论）、科研绘图素材生产、学术写作成稿
  ——这些由相邻课题承担。
- 页面上不出现材料之外的论断与数字；材料缺图时用占位框而非编造图。
- 导出质量依赖环境渲染器；无渲染器时交付 PPTX 与失败记录，不伪造预览。

## 目录

- `SKILL.md`：Skill 本体（触发条件、标准流程、异常处置）。
- `docs/deck_spec.md`：规划规范（字段、受控词表、听众画像、纪律）。
- `docs/failure_analysis.md`：基础 Agent 高频失败 → 对策 → 核对。
- `docs/case_walkthrough.md`：端到端合成走查案例与独立复跑方法。
- `templates/`：规划骨架示例、四套听众叙事模板、交稿自查清单。
- `examples/minimal_example.md`、`examples/gold_standard_page.md`：最小
  调用示例与页级金标准（示意输出均已标注）。
- `scripts/`：extract_case / build_deck / export_deck / check_deck /
  build_result / selfcheck / pixels / common。

## 维护

- 修改脚本后必须复跑 `python3 scripts/selfcheck.py`（正例 + 13 类负例 +
  模板克隆路径 + 重复运行指纹，全绿才可交付）。
- 版本：v2.0（2026-12）：evidence 支持 query（resolve_quotes.py 解析为
  逐字 quote+locator，消除转写失败）、check_deck 内容质量提示（备注缺
  讲法动词/正文无证据/QA 无数字无页码/claim 空洞措辞）、build_result
  自动回填顶层 evidence/sources/change_log/human_confirm（result.json
  自含可复核）。
  v1.5：extract_case 自动生成 digest.md（开篇 + 关键段 + 题注），规划
  先读摘要而非全文，进一步压缩模型预算并稳定规划质量。
  v1.4：公式/符号丢失检测（symbol_loss + U+FFFD 门禁）与
  snapshot_page 原页快照、材料图低清警告；异常处置对齐评分细则。
  v1.3：deck_spec 新增 §9 页面质量标准（弱 vs 强对照）与朗读自查，
  SKILL 规划步骤挂接质量门禁。
  v1.2：新增 find_quote 证据定位助手、check_deck --plan-only 快速验
  规划、建稿后全件 XML 自校验、端到端走查案例。
  v1.1：论文原页快照嵌入（图表区三级回退）、build_result glob 入包、
  核对修复两轮上限、约束键名变体解析。
