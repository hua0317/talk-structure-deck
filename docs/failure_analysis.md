# 失败模式分析与本 Skill 的对策

对照题目指出的基础 Agent 高频失败，逐条给出本 Skill 的确定性对策及对应
的机器核对项。文末给出可复跑的回归题集。

## 失败模式 → 对策 → 核对

1. **把摘要和 Results 逐段搬成页面**。
   对策：规划先行——每页只能有一个 claim，role 受控，叙事骨架
   （problem→method→result→conclusion）由核对强制；body 限 6 条。
   核对：narrative（角色齐全、顺序正确、每页唯一 claim、要点数超限
   warning）。

2. **页数与讲述时长脱节**。
   对策：constraints 显式记录页数与时长；每页 time_sec 必填。
   核对：constraints（页数精确匹配；计时总和 85%–110% 容差带，越界即
   error）。

3. **图表与页内结论不对应**。
   对策：figure_refs 只能选择题注清单（captions.json）里存在的编号；
   无图源文件时用占位框并注明替换方式，不编造图。
   核对：evidence（引用编号不在题注清单即 error）。

4. **公式和引用编号错位、数字无出处**。
   对策：页面上的数字与编号全部来自语料或案例约束；公式乱码时改文字
   转述并定位原文页。
   核对：evidence（页上每个数字必须在语料/约束中出现，缺失即 error）。

5. **讲解备注缺失或与页面重复**。
   对策：notes 字段必填且要求写讲法（开场、停顿、强调、翻页），脚本
   自动加页码与计时标记。
   核对：narrative（notes <30 字符或与 body 复读即 error；notes 缺讲法
   动词给 warning 引导改写）；deck（notesSlide 逐页存在且带页标记）。

5.5. **证据引文手工转写出错**（引文差一两个字，核对反复失败）。
   对策：evidence 支持 `query` 短短语写法，resolve_quotes.py 把它换成
   原文中真实出现的逐字片段并补 locator；有把握时也可直接贴 find_quote
   输出的 `quote`。
   核对：evidence（quote 逐字命中，query 解析失败即 error）。

6. **导出后字体、配色、母版不合规**。
   对策：克隆模式保留母版/版式/主题/页面尺寸，字体继承模板主题；
   无模板时用 fc-list 探测回退并记录。
   核对：deck（页面尺寸与模板一致即查；字体须在主题或声明回退内）。

7. **被追问时没有任何准备**。
   对策：QA 预演为规划必需部分——机制、数据、对照、局限四类追问，
   每条带回答要点与 slide_ref；细节做备答页。
   核对：qa（<3 条实质问答即 error；slide_ref 悬空即 error）；
   narrative（无备答页给 warning）。

8. **听众错位**（给评委讲进度、给组会讲意义）。
   对策：audience 四字段必填，concerns 直接喂给 QA；听众画像速查表
   （deck_spec.md §2）约束背景比例与结论强度口径。
   核对：schema（goal/audience.profile 为空即 error，concerns 空
   warning）。

8.5. **公式或符号丢失被照抄上页**（乱码进成稿）。
   对策：extract_case 扫描语料中的 U+FFFD 与乱码模式并写入
   summary.json 的 symbol_loss；规范 §7 要求公式一律引用式表述
   （"式（3)，见原文 p.M"），关键公式页用 snapshot_page 嵌入原页快照。
   核对：deck（slide XML 含 U+FFFD 即 error）。

8.6. **材料图分辨率不足仍被放大展示**。
   对策：build_deck 嵌入时检测图像宽度 <800px，记 build 警告与
   change_records，建议改用论文页快照；低清事实写入 uncertainties。
   核对：deck_manifest 逐页 warnings 可复核。

9. **结论强度与证据不匹配**。
   对策：每条 evidence 带 strength 受控词表；preliminary 上页必须带
   "初步"字样（规范 §6）。
   核对：schema（strength 非法值即 error）；evidence（引文逐字命中；
   证据为 preliminary 而页面措辞无"初步/preliminary"标记即 error，
   inference 无对冲措辞给 warning）。

10. **过程不可复核、静默失败**。
    对策：全链路留痕——talk_plan.json（逐字证据）、evidence_map.json、
    deck_manifest.json、check_report.json、export_report.json、
    change_records.json 全部随 result.json 交付；extract_case 先写诚实
    stub；核对为硬性门禁，未通过则 status=partial 并列出剩余 errors。

## 回归题集（scripts/selfcheck.py，可复跑）

合成夹具：一篇含 Figure 1 / Table 1 与关键数字的迷你"论文"全文 +
5 页 10 分钟答辩约束。

- 正例：合规规划通过除 exports 外全部检查（本机无 Office 渲染器时
  exports 组的失败被单独断言）；两次运行 stats 指纹一致。
- 负例 14 类，逐类断言被对应检查捕获（退出码 1）：
  证据引用不在原文、图表编号不存在、页上数字无出处、页数不匹配、
  计时不匹配、备注缺失、备注复读正文、claim 缺失、主线乱序、QA 不足、
  非法 role、goal 为空、preliminary 证据无初步标记（结论强度失配）、
  替换字符混入成稿（公式/符号丢失，deck 组）、稿内 slide 被删
  （deck 组）。
- 模板路径：以 scratch 模式产物充当模板再建稿，验证克隆/适配模式保留
  页面尺寸并生成等价结构。
- 行为断言（正例）：query→quote 解析、内容质量 warning（备注缺讲法动
  词）、build_result 自动回填 sources/evidence/change_log 使 result.json
  自含可复核。
