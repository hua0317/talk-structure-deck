# 页级金标准（格式说明 + 合成示例）

> 本页定义"一页合格的学术汇报页面"的可检查标准，并给出一个**合成示例**
> （教学示意，非任何正式案例的答案）。正式运行的页面以当次案例材料为
> 唯一事实来源。

## 一页必须通过的八项检查

1. **唯一主张**：claim 一句话，≤160 字符，能独立讲出来；
2. **证据定位**：每条证据 {source_file, locator, quote}，quote 在来源
   全文中逐字命中；
3. **强度匹配**：established / preliminary / inference / speculation 与
   页面措辞一致（preliminary 必须带"初步/preliminary"字样）；
4. **图表引用存在**：figure_refs 的编号在题注清单中；
5. **数字可溯源**：页上每个数字在语料或案例约束中；
6. **备注不复读**：notes 给讲法（开场、停顿、强调、翻页），≥30 字符；
7. **计时入预算**：time_sec 汇总落在时长 85%–110%；
8. **版面合规**：要点 ≤6 条、每条 ≤120 字符，模板尺寸与字体合规。

以上 1–8 均由 `scripts/check_deck.py` 机器核对（对应 narrative /
evidence / constraints / deck 各组），人工复核时按同一清单抽查。

## 合成示例页（示例标注）

```json
{
 "id": "p05", "role": "result",
 "title": "Results on synthetic layouts",
 "claim": "The recovered order matches the original manuscript on all "
          "tested pages.",
 "body": ["Ordering matches the original manuscript for all tested "
          "two column pages."],
 "figure_refs": ["Table 1"],
 "evidence": [{"source_file": "fulltext_1.md", "locator": "p1 Results",
   "quote": "Experiments on synthetic layouts show that the ordering "
            "matches the original manuscript for all tested two column "
            "pages.",
   "strength": "established"}],
 "notes": "Report the outcome exactly as measured; do not generalize "
          "beyond two-column synthetic pages; point to Table 1.",
 "time_sec": 150
}
```

对应渲染效果：页标题 + 主张横幅（主题强调色）+ 1 条要点 + 右侧图表
占位框（Table 1）+ 页脚证据行 + 页码与计时；备注页含
"[Slide 5 | time 2:30 | role result]" 头与上述讲法。
