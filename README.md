# Stat Evidence 5.0

**一条统计结论能追溯到哪些观测？** 从 CSV、TSV、Excel、JSON 或只读 SQLite 读取科学数据，按独立样本与分析目标选取分母，生成可复跑的报告、统计表、诊断图和逐行证据。

[Agent 入口](SKILL.md) · [方法及限制](references/guide.md) · [实际对照](SUBMISSION.md) · [交付清单](references/rubric.md)

[稳健性与失败处理](references/decisions.md) · [交付数据结构](references/audit.md)

## 从合成例开始

在本目录执行。需要 Python 3.10+，科学包已安装时可离线跳过第一行。重复运行使用新目录。

```sh
python -m pip install -r requirements.txt
python -B scripts/case.py examples/case.json examples/synthetic.csv examples/plan.json demo --bindings examples/bindings.json
```

[数据](examples/synthetic.csv) 的 id 为独立样本号，arm 为组别，reading 和 baseline 为测量值和基线值，单位 mg/L，day 为日期。示例规定 NA 缺失，负读数无效，完全相同的同键记录只取一次。按[计划](examples/plan.json)先比较 A 与 B 的均值，另做三组探索性秩检验。下列均为示意结果。

| 查看文件 | 可以复核的事实 |
|---|---|
| demo/run/quality.csv、rows.csv | 18 条记录，1 条同键完全重复，保留 17 条。reading 有 1 条缺失和 1 条域外值 |
| demo/run/flow.csv、descriptives.csv | A 与 B 各有 6 条候选、5 条有效。C 的高读数保留 |
| demo/run/effects.csv、report.md、primary.png | A 组均值 10，B 组 7。Welch t=3，df=8，双侧 p≈0.01707，差值 3 mg/L，95% 逐项区间 [0.694, 5.306] |
| demo/run/analysis.json | 三组秩分析在临时去除第 18 条后重新计算总体与三项两两比较 |
| demo/result.json、bindings.json、review.json | [工单](examples/case.json) 对应字段、[数值绑定](examples/bindings.json)与核对状态 |

差值区间不含零，但包含示例中预设的 2 mg/L 应用界值。样本小，缺测和无效值可能影响估计，尚不能断言平均差异超过该界值。

## 换成自己的数据

先读取原始工单与字典。使用 prepare.py 生成 inventory.json、plan.draft.json 和 bindings.draft.json。填写草稿，另存为 plan.json 与 bindings.json。按 [方法表](references/guide.md) 明确真实列名、来源、单位、键、允许值、分析与检验族。无表头文本请先提供 source.headers。若有同源数据库，将 mirror_source 设为所需的有序只读查询。按需使用以下命令，最后一行适用于有副本且已完成绑定的情形。

```sh
python -B scripts/prepare.py case.json measurements.csv work --mirror archive.sqlite
python -B scripts/run.py inspect measurements.csv plan.json
python -B scripts/run.py inspect archive.sqlite
python -B scripts/case.py case.json measurements.csv plan.json output --mirror archive.sqlite --bindings bindings.json
```

没有副本时去掉 --mirror 和路径。尚未绑定时去掉 --bindings 和路径，此时退出 2 表示待交付。先读 run/conclusions.md、run/answers.json 及 run/report.md，再按 [交付步骤](SKILL.md) 生成结果。状态 ok 仅覆盖计划执行与已实现的检查。退出码 2 或 partial 时检查 review.json、reconciliation.json 和逐项错误。主输入读取或规则错误时检查 failure.json。修正后改用新目录。

## 复用成果

| 问题 | 结果位置 | 核对要点 |
|---|---|---|
| 谁进入分析 | run/flow.csv、rows.csv、analysis.json | 记录、对象与配对使用不同分母 |
| 哪些组有差异 | run/conclusions.md 与 answers.json | 按预设对比逐项解释，原始和校正 p 分列 |
| 解释会怎样变化 | run/report.md 与 analysis.json | 分别检查候选重复、截尾、缺失界限与组内依赖的影响 |
| 能否独立复核 | run/execution.csv、code、manifest.json | 查询、环境、输入摘要、种子和实际运行记录 |
| 交付内容是否齐全 | review.json、result.json | 核对原工单全部字段、类型、路径和未完事项 |

## 自检与复现

```sh
python -B scripts/selfcheck.py
python -B scripts/check_evidence.py
python -B scripts/check_release.py
python -B demo/run/code/run.py run examples/synthetic.csv demo/run/plan.json demo/replay
python -B demo/run/code/verify.py demo/run demo/replay
python -B demo/run/code/deliver.py examples/case.json demo/run demo/bindings.json demo/result.json
```

三组自检分别有 25、25、26 个断言，包括预期返回 partial 的反例。复跑请使用原始输入与同版 run/code，按 manifest.json 核对版本、种子和文件摘要。数据许可由原始提供方决定，运行目录含原始观测，分享前检查授权和隐私。

本版在 Python 3.12.16、NumPy 2.3.5、SciPy 1.16.3、Matplotlib 3.10.8、openpyxl 3.1.5、xlrd 2.0.2 下验证。SQLite 由 Python 提供。仅 Excel 读取需要对应的工作簿依赖。维护时先跑三组自检和适用的新数据回归检查。反馈请附最小脱敏输入、规则和版本。复杂抽样、纵向依赖、生存分析和混合模型需另行建模。
