# 汇报规划规范（talk_plan.json schema 与组织规则）

本规范是 `talk_plan.json` 的唯一权威定义。核对脚本 check_deck.py 按本文
执行；填写规划前必读。

## 1. 顶层字段

| 字段 | 类型 | 必填 | 说明 |
|-|-|-|-|
| `case_id` | string | 是 | 从 /input/case.json 复制 |
| `goal` | string | 是 | 一句可检查的目标句，能判定达成与否 |
| `report_type` | string | 是 | group_meeting / defense / review / seminar / other |
| `audience` | object | 是 | 见 §2 |
| `constraints` | object | 是 | 见 §3 |
| `template_path` | string|null | 是 | 选定模板/起始稿的绝对路径；无则 null |
| `pages` | array | 是 | 见 §4 |
| `qa` | array | 是 | 见 §5 |
| `uncertainties` | array | 是 | 材料缺口、冲突与无法判断项（无则 []） |

## 2. audience

- `profile`：一句话听众画像（谁、场合）。
- `prior_knowledge`：听众已知什么，决定背景铺垫比例。
- `concerns[]`：听众最可能追问的点；每条应对应一个页面安排或 QA 条目。
- `terminology_scope`：术语解释范围（哪些必须现场解释、哪些可直接用）。

听众画像速查（决定取舍，不改变事实）：

| 场合 | 重点 | 背景比例 | 证据深度 | 结论强度口径 |
|-|-|-|-|-|
| 组会 group_meeting | 方法细节、进度与风险 | 低 | 方法/数据可展开 | 如实标注初步结果 |
| 答辩 defense | 创新点与边界 | 中 | 关键证据必给定位 | 边界主动声明 |
| 评审 review | 结论与证据强度 | 低-中 | 每个主张配强度标记 | 严格区分 established / preliminary |
| 跨领域 seminar | 问题动机与意义 | 高 | 少公式多示意 | 术语全解释 |

## 3. constraints

- `duration_min`：整数分钟；`slide_count`：规定页数；`language`：
  zh/en；`slide_count_includes_backup`：默认 false。
- 页计时规则：每页 `time_sec` 必填（备答页为 0），正文页合计须落在
  duration×60 的 85%–110%。经验分配：title ≤0.5 分钟；problem/背景
  合计 ≤25%；method ≤30%；result ≥25%；conclusion ≤1 分钟。
- 页数规则：正文页数 = slide_count（backup 不计，除非
  slide_count_includes_backup=true）。

## 4. pages[] 页面字段

| 字段 | 规则 |
|-|-|
| `id` | 唯一，建议 p01…pNN |
| `role` | 受控词表：title, agenda, background, problem, gap, method, result, comparison, limitation, conclusion, outlook, backup |
| `title` | 页标题，非空 |
| `claim` | 本页唯一主张，一句话 ≤160 字符；title 页可空 |
| `body[]` | ≤6 条，每条 ≤120 字符；只放必须上页的 |
| `figure_refs[]` | 只能引用 captions.json 中存在的编号（Figure 2 / Table 1 / 图 3） |
| `image` | 可选 {"path", "caption"}；只能指向材料实际提供的图文件；宽度 <800px 会触发低清警告，此时优先改用快照 |
| `snapshot_page` | 可选整数（1-based 源 PDF 页码）：把该论文页整页快照嵌入图表区，用于关键公式页、分辨率不足的原图等；注明来源页 |
| `snapshot_source` | 可选：多 PDF 时指定快照来源文件名，默认第一份 source_material |
| `evidence[]` | 每条 {source_file, locator, quote\|query, strength}；quote 为来源全文逐字片段、query 为会在原文中逐字出现的短短语（resolve_quotes.py 可把 query 换成逐字片段并补 locator）；核对逐字命中；strength ∈ established / preliminary / inference / speculation |
| `notes` | 讲稿要点 ≥30 字符：讲法、停顿、强调、翻页动作；不得与 body 复读 |
| `time_sec` | 整数秒；备答页 0 |

叙事骨架：problem/gap → method → result → conclusion 的顺序必须成立；
backup 只能出现在末尾。title 恰好一页且在第一页。

## 5. qa[] 问答预演

≥3 条，覆盖机制、数据、对照、局限四类中的至少三类；每条：

- `question`：以听众口吻提出；
- `answer_points[]`：口径一致的回答要点（与页面 claim 不矛盾）；
- `slide_ref`：回答时翻到的页面 id 或 "backup"；细节页做成 backup 页。

## 6. 证据强度口径

- established：材料明确给出（实验结果、定理、直接观测），页面上用确定
  语气；
- preliminary：材料自述初步/进行中，页面上必须带"初步"字样；
- inference：由材料推得但材料未明说，页面上用"提示/表明可能"，并在
  evidence 中给出推导依据的逐字引文；
- speculation：讲者判断，原则上不上正文页，只许进 notes 并标注。

## 7. 数字与引用纪律

- 页面上每个数字必须在来源语料或案例约束中出现（核对脚本逐个数检查）；
- 引用编号（Figure/Table/参考文献号）必须与题注清单一致，不得凭记忆
  编号；
- **公式与特殊符号一律不转写**：PDF 抽取常丢失数学排版；页面上用
  "式（3)，见原文 p.M"式引用表述，关键公式页用 `snapshot_page` 嵌入
  原页快照；extract_case 检出符号丢失（U+FFFD/乱码）会在
  summary.json 的 `symbol_loss` 中标记，含替换字符的页面无法通过核对；
- 材料中相互矛盾的数值：以上页必要性最小的方式处理，并在
  `uncertainties` 说明取舍。

## 8. 模板纪律

- 克隆模式下不改母版、版式与主题；内容放文本框，溢出靠压缩措辞解决；
- 页面尺寸永远与模板一致（核对脚本检查）；
- 字体只用模板主题字体或建稿时声明并记录的回退字体。

## 9. 页面质量标准（弱 vs 强对照）

评审按"每页一个可讲出的主张 + 支撑要点 + 可讲解的备注"给分。填写时
对照下表自查（均为合成示例）：

| 元素 | 弱（不得分写法） | 强（目标写法） |
|-|-|-|
| claim | "Our method is good." | "恢复的阅读顺序在全部受测双栏页面上与原稿一致。" |
| body | "We did experiments and it worked well." | "3 组独立重复中产率由 3.5 升至 18.2 mg/L（Table 1）。" |
| body | 整段照抄论文摘要 | 每页 3–5 条，每条一个信息点，数字必带单位与出处指向 |
| notes | "讲这一页。" | "先报结论再指 Table 1；被问泛化时翻到备答页 p08；此页 2:30。" |
| evidence | 凭记忆大意复述 | 从 find_quote 输出复制的逐字句 + 页码定位 + strength |
| qa | "会问你做了什么？" | "为什么分带优于整页切两栏？→ 答：页眉/通栏公式会被切断（p03）" |

判定口诀：claim 能否脱稿一句话讲出；body 每条能否指到论文某页；
notes 是否告诉讲者"怎么讲、何时停、被问去哪"；qa 的追问是否真的能
被 slide_ref 页面回答。

## 9.1 朗读自查

进入 `--plan-only` 核对之前，把每页 claim 用一句话读一遍：读不顺就
继续压缩；任何一页找不到对应证据页就换主张，不要先留空。
