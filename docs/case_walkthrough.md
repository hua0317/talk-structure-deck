# 端到端走查案例（合成材料，教学示意）

> 本走查使用的"论文"为自包含合成材料，全部输出为**示意**，用于演示完整
> 链路与他人在无正式案例情况下的独立复跑方法；不构成任何正式案例答案。

## 场景设定（合成）

- 材料：`paper.pdf`——一篇 5 页短文，含 Figure 1（流程图）与 Table 1
  （产率对比），关键句："Yield rises from 3.5 to 18.2 milligram per
  liter across three independent preparations."
- 约束：答辩委员会、12 分钟、8 页、英文、无组织方模板。

## 逐步操作与中间产物

1. `extract_case.py`：summary.json 报告 1 份来源（pdftotext，5 页）、
   2 条题注、无模板警告；result.json 立即落盘（partial stub）。
2. 规划前用 `find_quote.py` 锁定证据：
   `python3 scripts/find_quote.py --parsed /app/work/parsed --query "Yield rises"`
   → 返回 `[fulltext_1.md p4] Yield rises from 3.5 to 18.2 milligram ...`，
   直接作为 evidence.quote 候选。
3. 按 `templates/narrative_patterns.md` 的答辩骨架裁剪为 8 页，填写
   talk_plan.json（goal：让委员会认可方法就绪并理解边界；页 p04 为结果
   页，引用 Table 1）。
4. **先验规划**：
   `python3 scripts/check_deck.py --plan ... --parsed ... --plan-only --outdir /app/work/check_plan`
   退出码 0 才进入建稿——把证据/页数/计时错误拦在最便宜的时刻。
5. `build_deck.py`：无模板 → 默认 16:9；p04 的图表区自动嵌入
   manuscript 第 4 页快照（含 Table 1）；change_records.json 记录
   `mode: scratch_default`、`figure_snapshots: ["p04"]`、字体探测结果。
6. `export_deck.py`：soffice 导出 deck.pdf，pdftoppm 出 page-1..8.png，
   export_report.json 记录工具与逐页像素检查。
7. `check_deck.py` 完整核对：`status: pass`，stats 指纹
   （pages 8 / evidence_hits 7 / qa_items 4 / total_time_sec 700）。
8. `build_result.py`：result.json 含 output_contract 四字段
   （editable_deck / page_evidence_map / render_record / qa_prep）、
   case_id、status success、sources、uncertainties（本例记录"无组织方
   模板，使用默认版式"）、change_log；随附 deck.pptx、deck.pdf、
   page-*.png、talk_plan.json、evidence_map.json、三份报告。

## 复核者如何独立验证

- 打开 deck.pptx 抽查任意页：页脚证据行 ↔ evidence_map.json ↔
  talk_plan.json 的 quote ↔ 论文对应页，四点一致；
- 对照 check_report.json 的 stats 与 check_deck 重跑结果（指纹一致即
  过程可复跑）；
- change_records.json 给出模式、字体、快照与备份位置，可据此复现同一
  版式。
