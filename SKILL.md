---
name: stat-evidence
description: 用真实科研表格、实验记录和 SQLite 完成统计分析与结果解读。核对字典、缺失、异常和重复，执行描述统计、分组或配对检验、效应量与区间、分层相关和回归，生成可核验结论、图表、代码及符合原工单的 result.json。适合有原始观测和明确分析问题的任务。
---

# Stat Evidence 5.0

目标是逐条回答真实工单。脚本减少重复计算和转录，统计设计、来源解释及原样交付由你负责。禁止从示例或数据集名称推定答案。

## 1　用实际文件确定交付内容

先读 `/input/case.json`、实际 task.md、资源清单、原件、字典和库表。逐项列出原问题、目标量、方向、指定方法、精度、证据范围、文件名和 `output_contract` 全部字段与类型。记录冲突、页表位置、版本、表头、首尾行和单位。不要按领域标签猜内容或改用外部版本。Harbor 中设以下路径，本地用实际路径。将 DATA 设为确认的主数据文件。

```sh
S=/skills/weekly-skill
W=/app/work
O=/app/output
C=/input/case.json
mkdir -p "$W" "$O"
python -B "$S/scripts/prepare.py" "$C" "$DATA" "$W/start"
```

无表头文本在命令末加 `--headers 列名1 列名2 ...`，有同源副本加 `--mirror "$DB"`。主库或工作簿先查看 inventory.json 的表或工作表，再用新目录加 `--source "$W/source.json"`，其中写 `{"source":{"sheet":"实际表名"}}` 或带 source.query 的选取规则。检查行数，确认首行未丢失。

## 2　把科学判断写入计划

将 plan.draft.json 另存为 `$W/plan.json`，按[完整例](examples/plan.json)填实。填 source_ref 和 independent_unit，确认所有 fields 的类型、单位、na、合法范围、编码。类别编码用 category 字符串，id 保留前导零。分组描述用 profile_by 数组。未知单位先核实，无法查明保留问号，依赖该字段的分析会暂停。键无证据用空数组和 keep。仅按证据合并重复。可用 observation_fields 指定不含自动行号的完整测量列，另算重复候选的影响。不要把相同测量直接判成同一对象。

同源文件与 SQLite 都存在时，填写 mirror_source.query，列别名对应 fields，按稳定键排序。读主外键、类型、单位、查询前后行数和未匹配记录，核对全行重数。不同表先判断连接基数并保存 SQL。见[双源、分层与回归](references/audit.md)。

每个问题建立独立作业，含 id、question、why、method、y。主问题优先。先按设计选择目标，不能根据 p 值更换假设。工单指定口径优先，未覆盖的部分实际补算，保留适配代码与证据。

| 目标 | 设置和必须检查的条件 |
|---|---|
| 描述、频数、列联 | describe 或 frequency，可加 group。categorical 加 x。报告分母、缺失、单位、中心、离散、分位数和分布，检验前查稀疏格及期望数。 |
| 独立组均值 | group 和 order 明确前减后。两组 welch，多组 welch_anova 加 posthoc。经典 student、anova 需共同方差依据。核查组内 Shapiro、Q-Q 和中位数 Levene。trim_check 可补 20% 截尾差。 |
| 秩与配对 | 分布比较 mannwhitney 或 kruskal。配对用 paired 或 wilcoxon 加 pair，先检查键、完整对和差值分布。秩比较不能直接解释为均值或中位数之差。 |
| 相关 | pearson 或 spearman 加 x。结合散点、非线性、异常与分层。预先有合理分组时，pearson 加 strata，复核合并与层内方向和区间。 |
| 回归 | ols 加 predictors。检查线性、残差、异方差、VIF、杠杆和 Cook 距离。若有依据，可加 cluster 数组核查组内相关。HC3 不解决依赖，CR1 需簇间独立。 |

默认双侧、95% 逐项区间、主检验按 family 做 Holm、每组事后比较单独成族。若要求跨作业校正、特定事后检验、非线性或复杂设计，就按工单另算并写明。见[字段与方法](references/guide.md)及[稳健性与失败处理](references/decisions.md)。

## 3　计算、绑定与复查

先看 bindings.draft.json。将真实合同写入 `$W/bindings.json`，替换所有 $need。用 `{"$from":"/answers/questions/作业名/answer"}` 取简答，`/answers/claims` 取带来源的统计表，`/answers/questions/作业名/analyses/0/estimate` 取点估计，`/run/analyses/0` 取完整数值。可用 /case、/profile、/brief。附加领域解释与来源，按原合同选取字段和嵌套，artifacts 列附件路径所在的 JSON 指针。参考[绑定](examples/bindings.json)。

```sh
python -B "$S/scripts/case.py" "$C" "$DATA" "$W/plan.json" "$O" --bindings "$W/bindings.json"
```

有副本时末尾加 `--mirror "$DB"`。这一步计算、核验、写 result.json。若先取数，去掉 --bindings 和路径，预期返回 2，保留 run 与草稿。读 `run/conclusions.md`、`run/answers.json` 后完善映射，再执行以下命令。已成功生成时跳过 --build 行。

```sh
cp "$W/bindings.json" "$O/bindings.json"
python -B "$S/scripts/deliver.py" "$C" "$O/run" "$O/bindings.json" "$O/result.json" --build
python -B "$S/scripts/deliver.py" "$C" "$O/run" "$O/bindings.json" "$O/result.json"
```

复杂合同可直接编写适配器，再运行 `python -B "$S/scripts/contract.py" "$C" "$O/result.json"` 并执行原题指定校验。工具检查不代替文字要求。64 次请求、900 秒内先保存已完成的真实结果，保留复核时间，失败后用新目录重跑。

## 4　最终答案要让研究者读懂

- 对每个问题写明对象、方向、样本量、诊断数值与方法理由、效应单位、区间算法、统计量和 df、原始和校正 p。用工单语言解释差异和精度。实际阈值无来源时保留判断，无显著性不证明等效，关联不证明因果。
- 查 quality.csv、flow.csv、cells.csv、outliers.csv 和 reconciliation.json。按问题写明原始、键隔离、筛选、缺失、无配对与纳入数。对照 scenarios，说明样本范围、方向、幅度和判断是否改变，主分析保留真实极端值。列出需要人工确认的条件。
- 打开实际图，核对样本、图种、单位、误差条、标签和可读性。保留绘图源码、数据、版本、种子、选取快照、日志和复跑入口。按需交付可编辑文件及预览。
- [逐项验收](references/rubric.md)。在规定路径交付 result.json 和全部附件，保留原 case_id、完整字段、主答案、状态、来源、修改和不确定性。区分缺材料、无法判断和执行失败。退出码 2 时查 review.json 和各项错误。检查最终 JSON 与附件一致，不要仅返回内部摘要或文件路径。
