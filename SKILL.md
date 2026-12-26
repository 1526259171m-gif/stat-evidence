---
name: stat-evidence
description: 从科研表格或 SQLite 的实测记录完成统计分析与结果解读。核对原始行、字段单位和数据库副本，做描述统计、组间或配对检验、效应量、区间、分层相关及回归，生成可复跑图表、结论与证据。适合有明确问题和可核验输入的科研数据。
---

# Stat Evidence 4.0

先回答工单实际问题。让每个结论都能追溯到取数、样本、计算和区间。脚本从实际文件计算，示例只说明接口。不得假定数据、字段、方法、结论或预装环境。

## 先读再跑

1. 读 `/input/case.json`、实际 `task.md`、资源清单、字典、来源文件及数据库。逐字抄下 `case_id` 与 `output_contract` 的字段、嵌套、类型、格式、指定产物和每条任务。以真实原件优先，标出页表、来源路径、字段和冲突。查看原文件头尾、缺失码、精度和分组。别把首条无表头数据当列名。无第二来源就报告范围，不自行下载替代品。
2. 在 Harbor 令 `S=/skills/weekly-skill`、`W=/app/work`、`O=/app/output`。本地将 S 改成 Skill 根目录。写入 W 和 O，保持输入只读。以下命令中的 DATA、DB 用真实路径。先完成主要计算，给附加分析、解释和合同核对留时间。平台预算为 64 次请求、900 秒。

```sh
S=/skills/weekly-skill
W=/app/work
O=/app/output
C=/input/case.json
mkdir -p "$W" "$O"
python -B "$S/scripts/case.py" "$C"
# 有表头的 CSV 或 TSV
python -B "$S/scripts/run.py" inspect "$DATA" > "$W/input.json"
# 无表头或非默认格式时改用下一行。先在 plan.json 填好 source.headers、delimiter 等
python -B "$S/scripts/run.py" inspect "$DATA" "$W/plan.json" > "$W/input.json"
# 有 SQLite 时先读表名、类型、主外键和行数
python -B "$S/scripts/run.py" inspect "$DB" > "$W/schema.json"
```

3. 仿照 [plan.json](examples/plan.json) 写 `$W/plan.json`。先确定独立单位、比较方向、分析范围、目标量、假设族、缺失规则与来源。精简接口如下。具体语法见[方法表](references/guide.md)和[双源、分层复核](references/audit.md)。

| 计划字段 | 填写要点 |
|---|---|
| case_id, source_ref, independent_unit | 真实标识、证据定位、独立性依据及限制 |
| source, mirror_source | CSV 有表头用 {}，无表头设 headers 数组。工作表用 sheet。SQLite 用 query 和 params，SELECT 列别名与字段对应，按稳定键排序。仅存在第二来源时填 mirror_source。 |
| fields | 按原字典列出全部相关列，如 `{"g":{"type":"category"},"x":{"type":"number","unit":"cm","na":["NA"]}}`。类别码用字符串，数值需单位。未知单位先查证，能做的部分单独进行。 |
| key, duplicates | 可信唯一键用字段数组，否则 [] 并 keep。按证据才用 collapse_key。缺键隔离，同键冲突查原件。相同观测与技术重复分开判断。 |
| profile_by | 可选分层字段数组，自动形成全字段总体和各层描述、缺失率、频数及异常行表 |
| analyses | 每项含 id、why、method、y。按实际设计加 group、order、pair、x 或 predictors。限制水平、过滤和派生变量都要给依据并留代码。 |

## 选对估计目标

- 先检查分布、单位、设计与独立性。均值差用 welch，多组用 welch_anova 加 `posthoc:true`。若指定经典 anova 或 student，报告等方差依据和偏离时的敏感性核查。组内 Shapiro、Q-Q、中位数 Levene 作为诊断，不按 p 值换假设。小样本有明显偏态时，分布比较可用 mannwhitney 或 kruskal，秩差不能直接当均值差。配对用 paired 或 wilcoxon 加 pair，检查差值分布和同人同条件重复。
- 分类频数用 frequency，列联用 categorical。线性关联用 pearson，单调关系用 spearman。若有科学上合理的预先分层，可给 pearson 加 `"strata":"分层字段"`，同批完整记录分解组内和组间交叉乘积，检查合并方向能否代表组内方向。若主问题要求无条件全样本，另保留无 strata 的作业。
- 多元线性回归用 ols 加 predictors。检查函数形式、残差、异方差、VIF、杠杆、Cook 距离、重复配方或批次。斜率默认 HC3，另列经典结果。非线性、聚类或外推问题要另做匹配设计的分析。相关不推出干预效果。
- 默认双侧、95% 逐项区间、主检验按 family 做 Holm，各作业两两比较另成族。工单指定方法、精度、图、区间、校正范围优先。需要 Tukey、跨结局校正、置信带、特殊模型等时另写并交付实际执行的适配代码。不要按结果选族。

## 运行和读数

```sh
python -B "$S/scripts/case.py" "$C" "$DATA" "$W/plan.json" "$O"
# 同一张表另有数据库副本时，在上面命令末尾加 --mirror "$DB"
```

命令自动生成并复核 `$O/run`。若已写好绑定可同时加 `--bindings "$W/bindings.json"` 直接交付。退出 2 表示部分结果，先看 review.json、run/brief.json 的 checks、reconciliation.json 和 failure.json（如有）。修复后用新目录，保留变更记录。缺包时使用现有科学库或可验证公式，保留源代码、版本及限制。缺材料、无法判断、实际执行失败分开写。

1. 读 `brief.json` 和 `report.md`，回查 `quality.csv`、`descriptives.csv`、`flow.csv`。报告原始和各组有效 n，区分缺失、无效、重复、未配对、主动筛选。检查 `cells.csv`、`rows.csv` 与 `outliers.csv` 的记录号。对文件和库，查 SQL、字段单位、类型、重复次数、差异行。连接要另核查未匹配键和行数膨胀。
2. 逐问题给出单位、方向、样本量、中心与离散、诊断数值、选择理由、统计量及 df、原始与校正 p、效应及区间算法。按 `effects.csv` 与 `analysis.json` 复核。检查分布图、散点图或残差图是否回答问题，有单位、n、组别和误差条说明。打开实际 PNG，检查标签。保留可编辑数据和绘图源码。
3. 比较 scenarios 的原始和复算样本、范围、效应、区间及结论。真实极端值保留在主分析。说明方向、幅度和阈值是否改变。写出领域含义、潜在偏倚、替代解释与待确认项。没有实际意义界值就保留判断。不显著不等于等效，均值区间不代表个体范围。

## 交付原合同

原合同决定最终字段。若尚未写出 `$O/result.json`，参考[绑定示例](examples/bindings.json)，将实际字段逐项放在 template 中。例如 `{"$from":"/brief/checks/primary/tests/0/estimate"}` 取 id 为 primary 的估计。还可从 /run、/profile 和 /case 取原值。required_pointers 列必需路径，artifacts 列附件路径所在的 JSON 指针。

```sh
cp "$W/bindings.json" "$O/bindings.json"
python -B "$S/scripts/deliver.py" "$C" "$O/run" "$O/bindings.json" "$O/result.json" --build
python -B "$S/scripts/deliver.py" "$C" "$O/run" "$O/bindings.json" "$O/result.json"
```

超出绑定器支持范围时直接写适配器与校验。最终结果必须含原 case_id 和全部合同字段。将实际答案、来源定位、可用状态、不确定性及修改记录放到规定位置。核对文件路径、类型、数值和文字要求。不能仅返回附件路径或内部摘要。交付所需脚本、环境、复算命令和证据，清除无关草稿。若合同限制附加文件，按要求整理。见[自查表](references/rubric.md)。
