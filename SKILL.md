---
name: fieldplot
description: 对科研表格和 SQLite 执行可追溯的统计、双源核对和科研绘图。根据字段与研究问题选择图型，输出可复算的图注、数值、图件和逐图元来源；用于分组比较、分布、关联、趋势、构成和多指标面板。
---

# Fieldplot · 从数据字典到可核验图件

先读 `/input/case.json`、实际的 `task.md`、数据字典与材料，确认每条记录代表什么、来源版本、单位、缺失码、分类编码、病例或样本标识。逐项提取真实问题、指定图型、精度、统计口径、必交文件和原始 output_contract。把 case_id 和每项交付写成工作清单，能确认的结果尽早保存到 /app/output/result.json。按案例问题选择下列入口，任务要求优先。

```sh
S=/skills/weekly-skill
mkdir -p /app/work /app/output
cd /app/work
export MPLCONFIGDIR=/app/work/mpl
# F 是实际文件路径。CSV/TSV 看字段和行数，SQLite 看表和列。
python -B "$S/scripts/fieldplot.py" "$F" --inspect
```

| 案例需要解决的问题 | 入口与产物 |
|---|---|
| 整表清洗、分组摘要、重复/缺失、表与 SQL 对齐、相关矩阵 | [整表分析](references/tabular.md)。tabular.py 一次保存清洗表、变更、统计、有效分母、精确 SQL 结果和可选 SVG，verify_profile.py 从原快照独立复算。仅需标准库。 |
| 一组分布、组间水平比较、关联、趋势、构成 | [单视图参数](references/guide.md)。fieldplot.py 输出数据、计划、图注、PNG/PDF/SVG、灰度校样和绘图代码。check.py 复核逐点来源。 |
| 多个响应不同量纲、分组点重叠、多条时间轨迹或要求分面 | [多指标参数](references/encoding.md)。encode.py 按指标分别选取有效观测、统一同指标的组间尺度；svgcheck.py 从实际导出的 SVG 反查点位、颜色和形状。 |

使用与案例匹配的命令。在 /app/work 按实际字段及字典写计划；参考 plans 的可运行示例在 examples/。输出路径按案例原文填写，目录应新建或为空。将失败时的 failure.json 保留在工作目录，修正后重跑。

```sh
python -B "$S/scripts/tabular.py" "$F" profile.json /app/output/audit
# 如果同时给了数据库：在 profile.json 增加 reference.sql，并在上行追加 --reference "$DB"
python -B "$S/scripts/verify_profile.py" /app/output/audit
python -B "$S/scripts/fieldplot.py" "$F" plan.json /app/output/A
python -B "$S/scripts/check.py" /app/output/A
# 多指标面板可用以下两行代替单视图：
python -B "$S/scripts/encode.py" "$F" encode.json /app/output/panels
python -B "$S/scripts/svgcheck.py" /app/output/panels
```

## 统计与选图

- 先按字典区分 ID、类别、连续测量和有序时间。若来源同时含表和库，实际执行所要求的 SQL，保存查询、结果、行数、主键和过滤分母。用全行多重集或主键核对双方记录；差异时引用两边具体记录。分类代码的均值没有类别含义。
- 保留原值、整行和重复次数。对字典越界或 IQR 可疑值，区分标记和排除，给出理由。若任务要求删除、派生变量、单位转换或敏感性分析，在工作目录写可运行的预处理，记录前后值和样本数，随最终结果交付代码。
- 比较组间水平时保留原始分布和有效 n，用点加中位数/IQR；指定均值、SD、SE 或 CI 时按原文计算并画相应区间。用同一 ID 的差值或连线表现配对观测。按独立性、重复测量、分布和方差选择适当检验，注明假设、双侧性和多重校正；只在有计算依据时添加显著性标记。
- 分布用 ECDF，指定直方图时固定各组公共箱边。关联用散点；矩阵用固定 [-1,1] 色标和有效对数 n，检查常数列及总体/组内差异。趋势仅连接同一对象，按真实时间间隔绘制，缺测断线。构成仅用于可加和的非负量，列出整体分母。遇到严格指定图型或检验且工具未实现，请写案例专用脚本并交付。
- 横纵轴、单位、样本量、面板号、基线与色标服从字典和交付规格。跨量纲分面，分类用形状或线型辅助颜色。缩至目标栏宽检查字体、刻度、重叠、灰度和线宽。照片或空间图只有已知像素标定时才加比例尺。

## 交付和复跑

将每个问题逐项写入原始 output_contract 对应位置，保留 case_id、字段名称、类型、嵌套结构和原文指定的文件路径。图注应独立说明样本、单位、分组、有效 n、缺失口径、图中点/线/区间和数据来源。关键结论给带单位或分母的实际数字、对应表行/SQL、局限；报告每个输入快照、规则、运行版本、变更和不确定性。如果仍有缺件，按合同保留已完成范围、缺失原因与运行状态。可复算的中间表和图件与 result.json 同时落盘。

```sh
python -B "$S/scripts/check.py" --contract /input/case.json /app/output/result.json
```

打开所有引用的产物，核对极值、普通值和有缺失或重复的记录，再核对每个问题均有回答。合同检查器仅覆盖明确的字段/类型约束。只有固定案例的实际结果可用于平台对照。
