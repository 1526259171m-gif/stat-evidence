# 整表分析和双源核对

`tabular.py` 使用 Python 3.10+ 标准库。按字典选择真正的数值测量列；以数字编码的类别和标识列应保留为文本。一次输出所有列、所有原始行，数值缺测只影响使用该单元格的计算。计算针对能放入内存的表，成对计算量随测量列数的平方增长，请针对问题选列。

## 从样例开始

在 Skill 根目录运行以下命令。示例是三组模拟测量值，单位见计划；正式执行时更换输入、字典、问题和计划。

```sh
python -B scripts/tabular.py examples/series.csv examples/profile.json audit
python -B scripts/verify_profile.py audit
```

`profile.json` 保存输入快照、哈希、复跑命令、规则、记录数、单位与 SQL 输出索引。`clean.csv` 行序与主输入完全一致。`changes.csv` 给出原记录号、原值、变更原因和动作。文本保持字面值；只有字典声明的缺失码转为空，声明为数值但解析失败或非有限的值另记 invalid。样例第 16 条 signal 缺测，仍参与 hour 与 mass 的计算。

`summary.csv` 给出总体与每组各字段有效 n、缺失或无效数、均值、样本标准差和线性插值分位数。单点 SD 留空，缺组标签的记录仅进入总体。`pairs.csv` 保留每对字段的有效 n、Pearson r 及所有主输入记录号；常数列和少于 3 对的结果留空并给原因。组内与总体分别计算。把相关系数解释为描述性关联并报告 n；强相关时查看散点、分组差异和离群样本。

`matrix` 可省略。指定时输出带有数值、固定 [-1,1] 色标、字段索引和图注的矢量 SVG。可设 `fields` 调整面板顺序，`scope:"group"` 和 `group` 选择组内结果，`width_mm` 设置栏宽；从 `profile.json` 的 cell_text_pt 检查实物字号，过小可增大栏宽或分面。导出的图元可被 verify_profile.py 读回，与从快照复算的值逐一核对。若要 PNG/PDF、特定统计量、分组比较或明确指定图型，继续使用对应绘图入口。

## 同时提供表与 SQLite 时

先用 `fieldplot.py DB --inspect` 看实际 schema。以下为接口示例，只在本地表结构与字段确实相符时使用。完整参数可在 examples/profile.json 基础上增加以下字段。

```json
{
  "reference": {
    "sql": "SELECT sample, batch, hour, mass, signal FROM measurements ORDER BY sample",
    "compare_fields": ["sample", "batch", "hour", "mass", "signal"]
  },
  "queries": [
    {"question": "每组总记录和有效信号的样本量？", "sql": "SELECT batch, COUNT(*) AS n_rows, COUNT(signal) AS n_signal, AVG(signal) AS mean_signal FROM measurements GROUP BY batch ORDER BY batch", "params": []}
  ]
}
```

```sh
python -B "$S/scripts/tabular.py" "$CSV" plan.json /app/output/audit --reference "$DB"
python -B "$S/scripts/verify_profile.py" /app/output/audit
```

只读 SQL 使用数据库真实值。先确认缺失码和列实际存储类型；SQLite 的 AVG 对非数值字符串可能按零处理。字符串缺失码应在 SQL 中显式按字典转换，并与 summary.csv 的同组同分母结果比较。可用 ? 与 params 指定筛选阈值。在 query_01.json 中读取原始查询、列名、参数和类型保真的结果，CSV 供查看。空结果也保留列名与 0 行行数。提取原始数据库记录应保留主键并固定顺序。若主输入为 SQLite，在顶层给 sql；两边都是数据库时 queries 作用于 reference。

比较默认涵盖主表全部字段；遇到不同列名先给 SQL 别名，数据库特有主键可留在快照中。数值按十进制数精确比较，忽略 1 与 1.0 的表示差异，不容忍未记录的舍入；文本不折叠大小写、不剥去有效空格。按完整记录多重集比较，保留重复次数和每侧的记录号。只核对部分字段时说明范围。source_differences.json 按不一致的行型列出两侧定位；即使两边行数、均值相同也可检出差别。若任务定义容差或要求按主键逐字段给差值，应按字典补充该核查。各查询的研究含义与字典对应关系仍须人工核实。
