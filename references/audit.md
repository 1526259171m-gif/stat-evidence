# 从文件到结论的核对方法

## 字段和数据库

`python -B scripts/run.py inspect DATA PLAN` 只使用 PLAN 的 source。无表头文件在 source 里写 headers，列数必须吻合。SQLite 先省略 PLAN 检查 tables 与 database，再写 SELECT。每个查询都用稳定排序、唯一列名和有依据的单位。记录源表与查询行数、字段类型、主外键、空值、连接的一对多关系和筛选。SQL 的 COUNT(DISTINCT) 按数据库排序规则计算，不当作键唯一的证明。

同源复核可在 plan 中加入以下选项。实际运行给 case.py 加 `--mirror archive.sqlite`。若 SQLite 为主，使用 source 存 SQL，mirror_source 改为文件读取选项。原始 SQL 只执行已审阅的只读 SELECT 或 WITH。数据库须为静态快照。仅比较重命名后 fields 声明的列。两份资料需采用同一单位、缺失规则及编码。先在有来源依据的适配代码中完成异构转换并保留原表。不要为迁就精度差异直接放宽比较。

```json
{
  "profile_by": ["arm"],
  "mirror_source": {
    "query": "SELECT sample AS id, arm, reading, baseline, day FROM obs WHERE phase=? ORDER BY seq",
    "params": ["final"]
  }
}
```

- reconciliation.json 中 primary_sql、mirror_sql 给出可执行 SQL、原生非空计数、去重计数及可用数值列的最小值、均值和最大值。SQL NULL 不等于文本缺失码。全是数值存储的列才对照均值，避免文本被 SQLite 隐式转成零。数值汇总用相对 1e−9、绝对 1e−10 容差核对。
- comparison 按转换后行多重集比较。NULL、空白与声明的缺失码同类，域外数值按原因及转换数值比较。有效浮点值逐值精确比较，原始文本留在各自快照。left_only、right_only 给出从 1 开始的两侧未配上记录号，相同记录的多份副本只定位代表行。changed_unique_keys 仅在两侧同键各出现一次时指出错配列。marginal_excess 只用于诊断。
- matched 只说明所选字段和重数相同。无副本为 single_source，差异为 mismatch，缺副本或查询错误为 failed，字段单位未核实为 unresolved。后三者将本次状态降为 partial。核对失败时保留主表和已完成的估计，不能声称双源一致。

## 按分母阅读

quality.csv 按原始行统计 null 或 missing 以及其他无效原因。profile.json 和 descriptives.csv 使用键审核后记录，unavailable 包括缺失和无效。profile_by 可按多个变量分别分层，每个变量最多 60 层。频数和实际分母见 frequencies.csv。outliers.csv 的标记来自总体或相应层，和作业内完整案例的标记可能不同。analysis.json 每项 filtered_out 指筛选范围外的保留记录，excluded 仅在范围内记账。键隔离数、筛选外、范围内排除与实际纳入的和应等于原始行数。

## 分层相关与回归

```json
{"id":"association","method":"pearson","x":"baseline","y":"reading","strata":"arm","why":"描述预先指定的组别能否解释合并方向"}
```

按 x、y 和 strata 共同完整的记录计算。层数 2 到 30，数值型分层仅限已有明确离散含义的字段。若需全体 x、y 完整者的关联，另报无分层作业并说明样本差异。

各层交叉乘积是层内中心化后的乘积和。总交叉乘积等于各层交叉乘积之和加上各层人数乘层均值相对总体均值的偏差乘积之和。层内相关用层内交叉乘积之和除以两列层内平方和之积的平方根，等价于同时残差化组别哑变量。verify.py 通过最小二乘投影独立复算。相反符号只表示点估计方向不同。查看各层散点、区间、重叠范围和异质性，不能从符号推出机制。

g 层、n 条，控制 g−1 个组别参数，残差相关自由度 n−g−1，Fisher z 近似标准误 1/√(n−g−2)。依赖独立、近似正态与共同残差相关结构。样本不足、边界相关或无变异时相应区间留空。各层至少 4 条时，在每层内以整对观测为单位有放回抽样，保留该层人数。两种相关在同一次抽样计算，差值取 2000 次重算的百分位区间。有效抽样不足 95% 则留空。该区间以当前层构成为条件，不适用于不等抽样率或相关簇。不追加显著性筛选。

ols 的 model 给出经典同方差整体 F、残差标准误、训练 MAE/RMSE 和各斜率 VIF。Koenker 统计量为残差平方对含截距原设计回归所得的 nR²，按预测量个数取渐近卡方自由度。diagnostics.csv 包含原记录号、预测、残差、内部学生化残差、杠杆和 Cook 距离。杠杆超过 2k/n（k 含截距）与 VIF 超过 5 仅提示核查。核对系数用 QR 分解和 HC3 夹心矩阵，误差结构、线性和因果假定仍需单独判断。

## 结果绑定

`case.py CASE DATA PLAN OUT [--mirror SECOND] [--bindings B]` 调用 run、verify 和可选的 deliver。先读 answers.json 的 questions 和 brief.json 的 checks，按稳定的分析 id 取数。绑定可以引用 /brief/checks/作业名/tests/0/estimate、/profile/descriptives/0/n、/run/analyses/0/records、/case/case_id。确认数组索引对应正确的指标。绑定检查仅覆盖支持的合同子集。引用、条件、自然语言和特定附件需额外验证。使用 run/code 中同版脚本复核旧结果。
