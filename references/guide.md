# 使用与复核手册 · Fieldplot 1.0

所有命令从 Skill 根目录运行。输入文件使用原始列名，计划是 UTF-8 JSON 对象。Python 3.10+，推荐使用环境已提供的科学计算栈，SQLite 通过标准库 sqlite3。离线时先检查现有环境；独立安装可执行 `python -m pip install -r requirements.txt`。本地测试用 Python 3.12.16、NumPy 2.3.5、Matplotlib 3.10.8、Pillow 13.0.0、SQLite 3.55.0。使用无窗口 Agg，无网络服务。脚本与示例为本作品自带，示例为人为构造，软件包来自 PyPI，按各自许可证使用。字体使用 Matplotlib 附带的 DejaVu Sans 或本机已有的可覆盖字体，导出前按目标出版物确认字体许可。

## 一次完整调用（示例）

```sh
python scripts/fieldplot.py examples/assay.csv --inspect
python scripts/fieldplot.py examples/assay.csv examples/plan.json demo
python scripts/check.py demo
```

示例字典见 examples/assay.csv。sample 是独立样本标识，batch 为无序组，signal 为毫伏读数，NA 表示缺测。目的是比较典型水平及组内离散，选择原始点和分位数。示意输出如下，仅为接口示例。

```json
{"chart":"strip","n":8,"review":["Review changes.csv; exclusions apply only to this view"],"output":"demo"}
```

9 条输入中第 9 条读数缺失，记录在 changes.csv。各组 4 个有效值。A 的中位数为 2.5 mV，四分位区间 [1.75,3.25] mV；B 对应 5 和 [3.5,6.5] mV。纵线表示四分位区间，横线表示中位数，散点水平偏移只为避让。无法从例子断言统计显著或因果。打开 demo/figure.png 和 demo/proof-gray.png。独立复跑在 demo 下运行 `python fieldplot.py input_snapshot.csv plan.json replay`，比较 stats.json、marks.csv、图件。换字体或软件版本后图像字节可能改变。

## 计划字段

- 读取。CSV/TSV 有表头，sep 设单字符，encoding 默认 utf-8-sig。JSON 支持记录数组，嵌套时用 `"keys":["payload","rows"]` 这样的路径。SQLite 支持 .sqlite、.sqlite3、.db、.db3；先用 --inspect 看 schema，再用 `python scripts/fieldplot.py FILE PLAN --inspect` 核对实际查询输出。给列唯一名称，确定排序，避免二进制列。文件第一条数据记为 1，不计表头，带换行的 CSV 用记录号定位。
- 角色。case_id 按合同原样填写。source_note 写输入路径、表名、字典项、版本与出处。id 为记录标识列，group 为分类列，x 为数值或时间列，y 为单个响应列。宽表用 `"wide":["M1","M2"]` 取代 y 和 group，要求单位相同，保留记录号和原字段。样本数按每个系列有效观测计，宽表不能直接相加解释为独立样本。goal 对照 SKILL.md；auto 在指定时间格式、x、分组、单变量之间依次选择，构成必须显式指定。
- 时间。time_format 如 `%Y-%m-%d`，统一时区后以自 1970-01-01 起的日数定位，有偏移时转 UTC。相同系列重复时间会拒绝连线。缺失 y 在已知时间断开，完全缺行或缺失时间不能自动确定断点。
- 规则。missing 为去首尾空格后精确匹配的字符串数组，默认空串、NA、N/A、null、NaN；JSON/SQL 空值始终缺失。deduplicate 默认为 false，为 true 时按读取后的完整原记录保留首条。bounds 例如 `{"mass":[0,null]}` 指数值闭区间，越界保留待查。每组 n≥4 时标记低于 Q1−1.5 IQR 或高于 Q3+1.5 IQR 的 y 记录，偏态时尤其需要复核。非有限、缺失或类型错误仅排除相关观测，不进行隐式填补。审阅完全被排除的组，单独报告 n=0。构成图遇到排除、负量、零分母时中止。
- 呈现。title、x_label、y_label、group_label 为图中文字，x_unit、y_unit 为原始单位，无量纲须明确。order 是所有组名字符串的有序数组，labels 是原组到显示名的字典。xscale/yscale 默认 linear，log 仅限正数，xlim/ylim 为递增范围，不允许裁掉点。width_mm、height_mm、dpi 可适配栏宽，默认约 160×108 mm、360 dpi。PDF 采用 TrueType 嵌入设置，SVG 将文字转为路径，保留源代码方便编辑。遇到缺字，设置 font 为已安装且覆盖全文的字体族，或在任务允许下提供原名与译名对照。不要把单位猜成常见单位。

只读 SQL 计划示例（示意表名，需按真实 schema 改写）：

```json
{
  "goal": "association",
  "sql": "SELECT sample_id, dose, signal, batch FROM measurements ORDER BY sample_id",
  "id": "sample_id", "x": "dose", "y": "signal", "group": "batch",
  "x_unit": "mg", "y_unit": "mV", "source_note": "Example database, measurements"
}
```

## 产物与失败恢复

- input_snapshot.* 为原输入快照（库用只读备份）；source.json 含来源哈希和 SQL；raw.json 为解析后的原始行。plan.json 为执行计划，selection.json 为选图依据。clean.csv 中 record、source_id、field、series、x、y 定位原始值。changes.csv 逐项给出问题与动作，事件数可多于问题行数。
- stats.json 含 n、范围、均值、样本标准差（分母 n−1）、线性分位数，关联按组用有效值对计算描述性 Pearson r，少于 3 对或常量时留空。marks.csv 中 records 指向原始行，多行用竖线连接。ECDF 的 rank 行按位置记录各次跳升，重复值以最末跳升为该值的累计比例。分组点偏移固定种子 734 加组序号。汇总图元关联全部参与记录。
- figure.png、figure.pdf、figure.svg 与 caption.txt 配套。audit.json 保存尺寸、字体、坐标和核对数量；view.json 汇总本视图、版本与重跑命令；hashes.json 记录文件哈希。check.py 从 raw.json、clean.csv 和 marks.csv 交叉检查，使用标准库另算汇总值，容差为相对 1e-9、绝对 1e-10。哈希只能发现生成后改动。重叠预警以 4 pt 网格占用率估算，并非完整的感知测试。人工核查原字典、SQL 语义、日期解析、全部合同字段、视觉遮挡与文字。
- 目录须新建或为空。失败时查看标准错误及可写时的 failure.json。路径权限不足改用允许的工作目录，交付前确认目标路径可写。列缺失核查别名与分隔符；SQL 失败保存错误再修正。超过 6 个系列或 16 个构成类别时分面或按领域规则合并并记录映射，不能分面后无说明地改变分母。缺少绘图库时先用标准库做清洗和统计，按实际环境补写可验证 SVG 或报告部分完成。特殊图型、检验、单位换算、复杂分面与论文特定规范由 Agent 按案例另写脚本。升级依赖后重跑示例和负例并检查图件。
