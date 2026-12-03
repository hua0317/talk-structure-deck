# 交稿自查清单

在 build_result.py 之前逐项确认；任何一项为"否"都先修复再交付。

## 契约与状态

- [ ] `result.json` 存在，`case_id` 与 /input/case.json 一致
- [ ] `output_contract` 的每个字段都已填写（或如实为 null 并列入
      uncertainties）
- [ ] status 与核对结果一致：check pass → success；未通过 → partial
      且列出剩余 errors

## 内容质量

- [ ] 每页恰一个 claim，页数与时长符合 case 约束
- [ ] 每个 claim/数字/图表编号能在 parsed/fulltext_*.md 与
      captions.json 中找到（check_deck 已核对，抽查两页人工确认）
- [ ] evidence 的 query 已跑 resolve_quotes.py 换成逐字 quote（或
      直接贴 find_quote 输出的逐字引文）
- [ ] 结论强度与材料一致（初步结果带"初步"）
- [ ] 备注是讲稿而非页面复读（含讲法动词）；QA ≥3 条且 slide_ref 有效

## 模板与导出

- [ ] 页面尺寸/母版与组织方模板一致（模板缺失时已在 uncertainties
      说明）
- [ ] deck.pdf 与逐页 page-*.png 真实存在且非空白（导出失败时
      export_report.json 含探测链记录，status=partial）
- [ ] 用 PowerPoint/WPS/LibreOffice 打开 deck.pptx 抽查两页无乱码、
      无溢出

## 留痕

- [ ] talk_plan.json、evidence_map.json、check_report.json、
      export_report.json、change_records.json 均已 --include
- [ ] 逐页渲染预览 page-*.png 已入包（导出失败时例外并已说明）
- [ ] 模板/起始稿被替换时 original_deck_backup.pptx 已保留
