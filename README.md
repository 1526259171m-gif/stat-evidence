# Stat Evidence 2.1 · 统计分析与结果解读

Agentic Science Playground · `challenge-c0e1e220`

[Agent 调用入口](SKILL.md) · [数据字典与方法](references/guide.md) · [应用与验证](SUBMISSION.md) · [交付自查表](references/rubric.md)

从原始表格或只读 SQLite 到可复查的统计结论。每项分析都保存自己使用的记录号、排除的记录、估计量、区间和解释。可以检查一个均值差究竟来自哪些观测，也可以从源数据复跑整份报告。

## 快速运行

在本目录使用 Python 3.10 或以上版本。建议在独立环境中安装依赖。已安装科学计算包的离线环境可直接运行。Windows 可按本机情况用 `py -3` 替换 `python`。示例在全新的 demo 目录下生成结果，重复运行请换目录。

```sh
python -m pip install -r requirements.txt
python -B scripts/selfcheck.py
python -B scripts/run.py inspect examples/synthetic.csv examples/plan.json
python -B scripts/run.py run examples/synthetic.csv examples/plan.json demo/run
python -B scripts/verify.py demo/run
python -B scripts/deliver.py examples/case.json demo/run examples/bindings.json demo/result.json --build
python -B scripts/deliver.py examples/case.json demo/run examples/bindings.json demo/result.json
python -B demo/run/code/run.py run examples/synthetic.csv demo/run/plan.json demo/replay
python -B scripts/verify.py demo/run demo/replay
```

## 合成示例

[输入](examples/synthetic.csv) 的 id 是独立样本号，arm 是组别，reading 为测量值，baseline 为基线值，单位均为 mg/L，day 是记录日期。示例规则将 NA 视为缺失，负读数无效。主分析预先比较 A 和 B 的均值，另做三组探索性秩检验。数据、工单和以下示意结果仅用于演示。

| 要复核的问题 | 可查看的文件 | 示例预期 |
|---|---|---|
| 原始值去向 | run/cells.csv、run/rows.csv、run/audit.json | 18 条，1 条同键完全重复，保留 17 条 |
| 实际分母 | run/analysis.json 的 records 和 excluded | A、B 各有 5 个有效样本，C 的高读数保留 |
| 缺失与排除 | run/flow.csv | A、B 各有 6 个候选样本，各有 1 个读数缺失或无效 |
| 灵敏度 | run/analysis.json 的 scenarios | 仅在复算时排除第 18 条，重算三组秩检验与三项两两比较 |
| 可编辑数值表 | run/effects.csv | 每项检验一行，含分组人数、效应单位、区间、校正族大小和 p 值 |
| 方向与不确定性 | run/report.md、run/primary.png | A−B 为 3 mg/L，95% 区间约 [0.694, 5.306] |
| 推断 | run/analysis.json 的首项 tests | Welch t=3，df=8，双侧 p≈0.01707 |
| 可复跑性 | run/plan.json、run/source.json、run/code、run/manifest.json | 同环境复跑通过一致性检查 |
| 工单交付 | result.json | 主结果、证据和解释按 [示例合同](examples/case.json) 组织 |

A 组均值为 10，B 组为 7。差值区间排除零，但包含 2 mg/L 这一示例预先设定的应用阈值。当前数据不能确定差异超过该阈值。样本小，缺测和负值排除也可能影响解释。

## 使用自己的数据

先 inspect，按 [输入计划](examples/plan.json) 重建字段、键、分组、分析与假设族。核对 [调用规则](references/guide.md) 后运行。按实际交付格式重建 [字段绑定](examples/bindings.json)，在指定位置复核生成的文件。仅有汇总量、复杂抽样、混合模型或生存分析需另行写明适用方法。

## 复核结论是否依赖个别观测

从 [自检](scripts/selfcheck.py) 的合成反例开始。两组各有 6 个读数，A 组含 100 这一极端值。全样本 A−B 均值差为 +9.8333。暂时去掉标记行后为 −5.5，方向与显著性判断都改变。2.0 会同时保存两套数值，主分析仍保留 100。查阅原始测量和采样设计后再解释差异。

自检使用当前可写目录下的临时空间。包含一个应返回 partial 的重复配对反例，最后应显示 25 项通过。若正式工单只允许特定检验，按工单设置参数并限制最终字段。维护版本 2.1。变更规则时保留旧计划、来源定位和对照输出，先复跑示例核验分母与区间，再检查实际数据。公开问题请给出最小脱敏重现和依赖版本。
