---
name: stat-evidence
description: 对科研表格和 SQLite 数据执行统计分析与结果解读。用于核实样本和单位、处理缺失与重复、计算描述统计、分组或配对检验、相关与回归、效应量和区间，交付可复跑的图表、证据及指定结构的结果。需实际观测或可核验的汇总量。
---

# Stat Evidence · 统计分析与结果解读

先确定要估计的量、独立单位、比较方向和合法分母。一个问题对应一条记录，包含取样规则、实际 n、方法依据、数值、区间、异常、证据和结论。按原工单逐项交付。运行脚本只完成其中的计算部分。

## 1　先读案例，建立交付清单

在 Harbor 中先读取 `/input/case.json`、实际的 `task.md`、`environment/resources.yaml`、字典、论文与原始表。根据实际文件位置调整路径。记录 `case_id`、来源版本、表和列、页码、单位、样本键、纳排条件、假设族、指定方法、精度、文件名和 `output_contract` 的每层字段。核对输入的真实行数、表头、首尾行和类别编码。遇到版本冲突，写明依据。不要用题目标签猜字段，不下载替代数据，不从示例推断答案。

在 `/app/work` 写计划和适配代码，在 `/app/output` 尽早保存实际完成的部分。每项任务记下“工单原文 → 计算或判定规则 → 产物位置 → 核查结果”。先检查包，再跑主要问题，最后补充敏感性分析。平台限 64 次模型请求和 900 秒，按需批量执行，保留时间验证最终 JSON。

```sh
S=/skills/weekly-skill
W=/app/work
O=/app/output
mkdir -p "$W" "$O"
python -B -c "import numpy,scipy,matplotlib; print(numpy.__version__,scipy.__version__,matplotlib.__version__)"
python -B "$S/scripts/run.py" inspect "$DATA" > "$W/profile.json"
```

`DATA` 设为实际源文件。无表头、非默认分隔符或编码时先填计划里的 `source` 再检查。运行方式与最小示例见 [README.md](README.md)。接口、方法和故障处理见 [references/guide.md](references/guide.md)。

## 2　样本与方法先行

按 [示例计划](examples/plan.json) 新建 `$W/plan.json`，全部替换为本案事实。写明 `source_ref`、`independent_unit`、字段类型、单位换算依据、合法范围、缺失码和主键。多个来源先读 SQLite 模式，列出主外键、SQL、过滤、连接前后行数和未匹配键。对同一数据的数据库与文件做逐值及重复次数核对。相同值可来自不同个体，须有来源证据才删除。若无可信键，保留并说明按行分析的限制，按要求比较去重前后结果。

- 按指标列出总体及分组的有效 n、缺失数和比例、均值、样本 SD、中位数、Q1、Q3、IQR、范围与单位。分类字段报频数、比例及分母。用原始记录号定位缺失、异常和冲突。若工单要求全字段，批量生成 `describe` 作业。不要对 ID 或分类代码求均值。
- 先画数据并检查分布、独立性、异常和设计。两独立组均值用 Welch，多组用 Welch ANOVA 加预设事后比较。配对按同一对象匹配，检查差值。检查组内或残差 Q-Q、Shapiro–Wilk 和中位数 Levene 的数值及限制。小样本偏态或离群时按目标做置换、稳健区间或秩敏感性分析。保留原定方法，无法成立时解释原因。限制和域值应来自材料。
- 区别均值、分布、比例和关联。明确比较方向、备择、阈值、校正族与实际意义界值。默认双侧、95% 逐项区间和 Holm。计划调整按工单记录，不根据 p 值更换方法。类别不连续编码为数轴。相关回归核查散点、非线性、混杂、共线性、异方差和杠杆点。重复测量、批次聚类或指定模型需另写匹配设计的代码。

## 3　运行、核对、解释

```sh
python -B "$S/scripts/run.py" inspect "$DATA" "$W/plan.json" > "$W/selected.json"
python -B "$S/scripts/run.py" run "$DATA" "$W/plan.json" "$O/run"
python -B "$S/scripts/verify.py" "$O/run"
```

打开 `report.md`、`analysis.json`、`audit.json` 和每张图。复核 n 平衡、方向、离群点、分组单位、统计量、df、原始与校正 p、效应量、置信水平和上下限。抽一组用 SQL、独立公式或另一个实现复算。只在展示时舍入。为每个问题用案例语言说明“谁比谁、差多少、估计多精确、能支持什么、还缺什么”。指出哪些离群行影响结论，如何处理后方向或大小是否变化。解释实际意义和替代解释。缺失多时给出分层缺失及潜在偏倚。无显著差异不能证明等效，观测关联不能证明因果。

脚本未覆盖的任务应实际补算并保存额外源码、输入映射、随机种子、环境和证据。缺包时用可用库或经核验的独立公式，注明限制。按需交付查询结果、可编辑图表与真实渲染预览。图上标清单位、n 和区间含义，检查中文字体、截断、颜色和异常点。需在根路径输出的文件放到指定位置。

## 4　按原始合同交付

以实际 `output_contract` 为准创建 `/app/output/result.json`。保留真实 `case_id`、大小写、嵌套、类型、顺序要求和关键数值。参考 [绑定示例](examples/bindings.json) 把计算结果直接填入相应字段。固定文件、代码或结构要求超出工具时，手工写适配器并逐项验证，绝不以内部 `analysis.json` 代替原合同。

```sh
python -B "$S/scripts/deliver.py" /input/case.json "$O/run" "$W/bindings.json" "$O/result.json" --build
python -B "$S/scripts/deliver.py" /input/case.json "$O/run" "$W/bindings.json" "$O/result.json"
```

将实际 bindings、适配代码和额外证据留在输出目录。检查最终文件能解析、数值无 NaN/Infinity、路径真实、报告数字和附件一致。内容包括主结果、来源定位、状态、不确定性、筛选变更及复跑命令。如果合同限制额外字段，把补充证据放在允许的附件中。材料缺失、信息不足、计算失败分别列明影响、可用部分与恢复办法。交付前重新按第一步清单逐项核对，包括文字规定。工具验证不覆盖全部科学判断。
