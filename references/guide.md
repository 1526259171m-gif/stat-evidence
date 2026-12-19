# 输入、估计与复核

## 数据接口

计划为 UTF-8 JSON。脚本均相对于 Skill 根目录运行，支持 Python 3.10+。查看 [完整小例](../examples/plan.json)。读取时保留源文件 SHA-256、原字段名与选取顺序。`_record` 是选取后第几条观测，从 1 开始。它不一定等于工作表行号或数据库主键。需要定位时保留主键和原行号。

| source 选项 | 用法 |
|---|---|
| 无 | 默认有表头、UTF-8，CSV 用逗号，TSV 用制表符。可设 encoding、delimiter。无表头设 headers 数组，首行会作为数据。空物理记录单列记录。 |
| sheet | XLSX 读取指定工作表缓存值，XLS 需要 xlrd。先核对合并单元格、日期和公式缓存，必要时另写预处理。 |
| table | SQLite 按表读取，有主键时按主键排序。先 inspect 查看 tables 和字段类型。 |
| query、params | 只读库上执行受信任的参数化 SELECT。明确 ORDER BY 唯一键。记录连接基数、重复键、NULL 及计量单位。正在写入的库需先获得一致的备份。 |
| array | JSON 对象中记录数组的键。也支持顶层数组和逐行 JSONL，记录必须平整且列结构一致。 |
| rename | 原列名到新列名的映射，保留大小写与空格的原始证据。 |

```json
{"source":{"query":"SELECT sample_id, arm, value AS reading FROM measures WHERE visit = ? ORDER BY sample_id, arm","params":[1]}}
```

可用 `python -B scripts/run.py compare A.csv A.json B.sqlite B.json` 核对两份选取结果。逐列名和字符串值比较，忽略行序，保留重复次数。NULL 单独处理。返回 2 表示存在差异。“1.0”和“1”会不同，进一步按字段规则核对数值容差、尾随空格、精度和对应主键。不可仅凭行数相同就认定两份输入一致。

## 字典与分母

- `case_id` 逐字取自工单。`source_ref` 给出数据来源、版本、页表或规则位置。`independent_unit` 写清对象、批次、技术重复、聚类和配对依据。`key` 是记录唯一键字段列表，多时间点应包含时间点。无可靠键时用空列表。空键列表不代表以全行作唯一身份。
- `fields` 只放需要的列，键为重命名后的列名。`type` 可取 id、category、date、number。CSV 的 ID 按文本处理。空白和 NULL 缺失，额外缺失标记放在 `na`。去首尾空白后按 `map` 对显式别名做映射。类别 `levels` 用字符串。日期 `format` 使用 strptime。数值按 Unicode NFKC 解析，`scale` 乘后加 `offset`，再核对目标单位的闭区间 `min` 和 `max`。未给上下限则不加界限。`unit` 必填，确知无量纲时可用 1。单位不明先回查字典。混合单位、检出限、千分符等要单独解析并记录，不能擅自把非数值映射为零。
- `duplicates` 取 keep 保留候选，error 遇重复停止，collapse_exact 仅合并组内整行相同者，collapse_key 在同键原始行完全相同时留首条，冲突则整组隔离。所有策略都隔离缺键记录。按需从 rows.csv 查看被排除者。留存相同观测时，确认没有伪重复再作独立推断。
- `cells.csv` 保存原始标量 JSON、转换值、单位和状态。`rows.csv` 包含留用及隔离记录，`clean.csv` 保留通过键审核的行，某项缺失不影响其他可用字段。`audit.json` 给出筛选前各字段计数、同键冲突和行数平衡。`analysis.json` 的 n_eligible 是筛选后待比较行数，n_used 是进入分析的行数，records 按组列出记录号。配对时实际检验 n 为完整对数。excluded 是本问题内缺失或未配对的行，工单主动过滤的行由计划另行说明。核对各组和每个字段的缺失数及分母。
- 每题只用该题必需变量的完整观测。`loss_warning` 默认为 0.30，仅用于提醒，并非可接受缺失率。先比较组间缺失、脱落原因和缺失前特征。必要时按合理边界做情景分析。若可识别性不足，明确仅限完整样本。不要将插补当实测。
- `snapshot.json` 是原表选取记录。原始文件需按许可保留。`plan.json` 与额外脚本共同记录主键、规则来源、换算、敏感性设定和偏离原因。CSV 中的原始文本使用文本模式导入，避免把带前导符号的单元格当作公式执行。

## 配置每个分析

`analyses` 是数组，每个元素需路径安全且唯一的 `id`、`method`、`y` 和选择依据 `why`。可加 `where` 例如 `{"visit":["post"]}`，按字段的允许值数组交集筛选。`group` 是组别列，`order` 列出纳入水平和方向。未指定顺序时按首次出现，主比较务必显式指定。`title` 控制图名，`plot:false` 关闭自动绘图。脚本支持以下方法。

| method | 输入和目标 | 推断与限制 |
|---|---|---|
| describe | 数值 y，可选 group | n、样本方差和 SD、SE、线性插值分位数、未缩放 MAD、偏度、超额峰度、均值 t 区间。缺少有效数据的指定层级保留 n=0，标记部分完成。 |
| frequency | 类别 y，可选 group | 按各组有效观测为分母，输出水平、频数和比例。字典 levels 中未观察到的水平保留零计数。若需全样本分母，需显式计入缺失。 |
| auto | group，target 取 mean 或 distribution | 依据预设目标与组数选择 Welch 系列或秩检验。先看分布和采样设计，不能用正态性 p 值自动决定研究问题。 |
| welch、student | 两独立组，前减后 | 均值差与双侧 t 区间。Welch 用各组方差和 Satterthwaite df。student 要有共同方差依据。附加描述性 Cohen d 用合并样本 SD，Hedges g 用近似小样本校正。区间对应原单位均值差。 |
| paired、wilcoxon | 两水平长表，pair 指对象列 | 只取两侧完整的对象。paired 使用差值 SD、df=n−1、配对差和 dz。Wilcoxon 假定差值对称，删除零差求秩，附带秩二列相关和原始配对差中位数的重抽样区间。注意浮点差造成的伪秩，按测量精度先明确舍入。 |
| mannwhitney | 两独立组的排序优势 | 双侧 U，Cliff δ 为胜出概率减落后概率，平局贡献零。小样本有并列值宜补充置换推断。 |
| welch_anova、anova | 三组及以上的均值 | Welch 加权 F 或经典 F，均报告组间平方和除总平方和的样本 η²。η² 用实际样本分配描述变异，与 Welch 加权 F 的权重不同。 |
| kruskal | 三组及以上独立样本的分布 | 并列校正 H，df=k−1，秩效应量 H/(N−1)。小组样本不足时用保持组大小的置换核对。 |
| pearson、spearman | x 与 y，同一行成对 | 前者线性相关与 Fisher z 近似区间，极端相关需核对是否确定性关系。后者考虑并列，n<30 时对绝对秩相关作 9999 次置换，p 加一修正。先检查散点和亚组混杂。 |
| ols | predictors 为数值预测量列表 | 含截距。输出原尺度系数、HC3 标准误与近似 t 区间、经典标准误与区间、R²、训练 RMSE、残差、杠杆和 Cook 距离。检查残差图、线性、共线性、缺失与批次。HC3 不解决组内相关。分类预测量先固定参照并哑编码。 |
| categorical | x、y 均为 category | 保存频数、期望、行列比例、未校正 χ² 和 Cramér V。2×2 用 Fisher 双侧，另列 OR 统计量，若非有限值则留空。其余稀疏表暂缓推断，见 cross_counts。V 的区间按整行重抽样，边缘频数为零的重抽样无效。边界值和小样本可能严重偏倚。 |

`posthoc:true` 为多组产生所有两两比较。均值用 Welch，秩用 Mann–Whitney，每个作业单独按 `post_adjust` 调整。主检验按 `family` 分族，默认 primary。回归斜率分别入族。`adjust` 和 `post_adjust` 可取 holm、bonferroni、bh 或 none。默认 Holm。若工单指定更大检验族或门控规则，统一收集原始 p 后另算。不可把每个事后选择的显著项各自设为一族。

## 解释与复核

默认 `alpha=0.05`，`seed=202612`，按作业 ID 派生独立随机流。双侧逐项区间与原始检验比较。校正后 p 与逐项区间可能不同。需要同时区间时按预定族重算。重抽样区间为 2000 次百分位区间，独立组分层抽样，配对及相关共享索引，有效次数不足 95% 时留空。重抽样效应量与检验的原假设可能不同，不能反过来从该区间判定检验。小样本、极端偏态、边界或大量并列时说明不稳定性。

样本量在 3 到 5000 且非常数时给出 Shapiro–Wilk，独立组提供以中位数为中心的 Levene。无明显证据拒绝假设并不证明假设成立。`margin` 是工单给出的非负实际意义阈值，用于均值差解释。没有来源时留空。

### 2.0 中的核查顺序

1. 打开 flow.csv。每行的 eligible 等于 incomplete、unmatched 和 used 之和。missing_y_fraction 是应用键规则、工单筛选和水平选择后，结局缺失或无效的行数除以该组符合条件的行数。组别缺失单列。逐字段缺失和具体行号见 flow。配对前对同对象同条件的多条记录报错，即使有一条结局缺失也需确认。缺键与同键冲突的更早处理见 rows.csv。
2. 打开 effects.csv。按 analysis 和 path 定位 analysis.json 中同一项检验。group_sizes 为有关各组实际行数。配对的两组人数相同，取其中一个人数作为对数。ci 为逐项区间。多项均值差和斜率另算双侧 Bonferroni 区间，尾概率为 α/(2m)，与所选 p 值校正独立。一族中未能估计的预定假设仍占一个名额。均值差另附 Cohen d 或配对 dz 的重抽样区间，分母为零的抽样无效。合并 SD 会受组方差和分配比例影响。最小组少于 10 时，Kruskal–Wallis 补充固定组大小、9999 次置换的原始 p，按加一规则计算。该补充未调整，也不替换主检验。
3. 打开各作业的 scenarios。复算使用主分析选定的组别顺序、估计目标、假设族、算法和种子。exact 仅对选取的全部原始字段完全一致的行保留首次出现者。iqr 在数值组内 n≥4 时按 1.5 IQR 标记，相关和回归取所有入模变量标记的并集。配对还检查差值，移除时整对处理。cook 单独暂时排除 Cook 距离大于 4/n 的模型行。各情形独立、不迭代、不改变主分析。frequency 仅作计数，不参与复算。计划中设 `"sensitivity":false` 可关闭这些额外模型，报告仍保留旧版两组描述性核对。
4. 比较 base 与 alternative。decision_flip 按校正后 p 与 α 判断，direction_flip 只记录严格符号反转。outside_primary_ci 是复算点估计落在原逐项区间外的描述性提示，不提供差异检验。family_only 表示当前作业样本未变，但同族校正结果受其他作业影响。替代拟合失败见 error，不能将其解释为结论稳健。复核删行是否改变协变量范围或目标人群。认定观察异常、独立重复和适用范围仍需研究设计证据。

退出码 2 表示分析部分完成或输入比对有差异。核对实际文件。缺字段、单位或查询失败时查看错误和 failure.json，检查表名、拼写、字典或只读快照。部分失败不会删除同批其他有效结果。修复后使用新目录复跑。用 `verify.py RUN [REPLAY]` 检查哈希、从选取快照再清洗、按记录号独立复算均值/中位数/SD、均值差与 t 区间关系。第二目录检查完整 analysis.json 一致性，需要同一输入、计划和软件环境。哈希用于核对变化，无法替代可信来源。

`deliver.py CASE RUN BINDINGS RESULT --build` 创建新文件，不能覆盖已有结果。bindings 内的 template 按实际合同组织。`{"$from":"/run/analyses/0/tests/0/p"}` 从 analysis.json 取原值，`/case/...` 从案例取值。required_pointers 逐条枚举人工确认的必需路径，artifacts 列出指向相对文件路径的 JSON 指针。去掉 --build 复核绑定、字段值和文件。检查器支持 required、properties、type、enum、items、长度、唯一性、数值上下限和 additionalProperties=false 等常见约束。涉及引用、组合模式或不同方言时需使用相应验证器。跨文件数值、自然语言约束和取舍仍要逐条查验。
