# 最小调用示例（示意，非正式案例结果）

> 以下输入与输出均为**教学示意**，用来展示接口与完整流程；不是平台固定
> 案例的运行结果。正式运行以 /input 实际材料为准。

## 输入

```
/input/case.json     {"case_id": "demo", "audience": "defense committee",
                      "duration_min": 12, "slide_count": 8,
                      "language": "en",
                      "output_contract": {"editable_deck": "...",
                                          "page_evidence_map": "...",
                                          "render_record": "...",
                                          "qa_prep": "..."}}
/input/task.md       "Organize the attached manuscript into an 8-slide,
                      12-minute defense talk ..."
/input/manuscript.pdf
/input/template.pptx  (可选；组织方模板或起始稿)
```

## 调用步骤

```bash
SK=/skills/weekly-skill   # 本地开发时为 submission-ppt-organize
python3 $SK/scripts/extract_case.py --case /input/case.json --input /input \
    --outdir /app/work/parsed --output /app/output \
    --plan /app/work/talk_plan.json --answers /app/work/answers.json
# → 阅读 parsed/summary.json，按 docs/deck_spec.md 填写 talk_plan.json
python3 $SK/scripts/build_deck.py --plan /app/work/talk_plan.json \
    --parsed /app/work/parsed --outdir /app/work/deck
python3 $SK/scripts/export_deck.py --deck /app/work/deck/deck.pptx \
    --outdir /app/work/deck --formats pdf,png
python3 $SK/scripts/check_deck.py --plan /app/work/talk_plan.json \
    --parsed /app/work/parsed --deck-dir /app/work/deck \
    --export-report /app/work/deck/export_report.json \
    --outdir /app/work/check
python3 $SK/scripts/build_result.py --case /input/case.json \
    --answers /app/work/answers.json --outdir /app/output \
    --include /app/work/deck/deck.pptx --include /app/work/deck/deck.pdf \
    --include /app/work/talk_plan.json \
    --include /app/work/deck/evidence_map.json \
    --include /app/work/check/check_report.json \
    --include /app/work/deck/export_report.json \
    --include /app/work/deck/change_records.json
```

## 示意输出（示例标注）

- `/app/output/deck.pptx`：8 页可编辑演示稿，每页含标题、唯一主张横幅、
  要点、图表占位/嵌入图、证据页脚、页码与计时；每页带真实演讲备注；
  末尾为备答页。**（示意描述，非正式案例产物）**
- `/app/output/evidence_map.json`（片段，示意）：

```json
{"pages": [{"page_id": "p03", "role": "method",
  "claim": "A staged dialysis protocol keeps micelles intact.",
  "figure_refs": ["Figure 1"],
  "evidence": [{"source_file": "fulltext_1.md", "locator": "p3",
    "quote": "We introduce a staged dialysis protocol with 42 buffer transitions",
    "strength": "established"}]}]}
```

- `/app/output/check_report.json`：`status: pass`（示意）；
  `stats: {pages: 8, evidence_hits: 7, qa_items: 4, ...}`。
- `/app/output/result.json`：含 case_id、status、output_contract 全部
  字段、sources、uncertainties、change_log。

## 自测

`python3 $SK/scripts/selfcheck.py`：内置合成题集，正例通过、13 类负例
全部检出、模板克隆路径等价，退出码 0 表示脚本行为符合预期。
