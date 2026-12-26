# 多指标编码接口 · Fieldplot 2

使用 requirements.txt 与 [基础手册](guide.md) 的输入规则。执行目录为 Skill 根目录，脚本与示例均随包提供。图表生成依赖 NumPy、Matplotlib 和 Pillow，SVG 核验仅需 Python 标准库。

```sh
python -B scripts/encode.py examples/series.csv examples/encode.json demo
python -B scripts/svgcheck.py demo
```

**仅为示例。** series.csv 模拟三条轨迹。sample 为记录号，batch 为轨迹，hour 是小时，mass 为克，signal 为毫伏，NA 表示缺失。两项测量单位不同，信号跨多个数量级，示例把信号设为对数轴，质量保留线性。C 组第 8 小时缺失信号，仅在该面板断线。不要用两个面板的斜率比较变化速率。示意输出节选为 `{"svg_points":35,"files":1,"group_marker_shapes":3,"faceted":true}`。

## 替换成实际输入

- 必填 case_id、source_note、goal、x、x_unit 或 time_format、measures。goal 取 association 或 trend。前者仅画散点，后者按同一对象的有序轴连线。标识字段设 id，组列设 group。分组与日期、SQL、JSON、缺失码、去重、order、labels、font 见基础手册，日期用 strptime 格式。不同指标按各自完整的配对计算 n，不做全表删行。时间点完全缺行时先按已知采样表补出缺测标识。
- measures 列 1 到 4 个对象，每个提供 field、unit，可选 label、scale 和 limits。原始值与单位必须对应。横轴由 x_label、xscale、xlim 控制，纵轴分别设置。log 为以 10 为底，仅接收正数，区间不能裁点。默认全页共用横轴域，每一指标统一纵轴域，避免分组自适应造成假差异。
- 3 组以内颜色与点形配对，趋势另配线型。超过 3 组、跨组出现相同坐标或 facet=true 时改为带直接标签的分面，每页最多 3 组，超过 3 组时颜色不再表示类别，最多 36 组。更多组按共同范围分批，另列全量索引。组内重合见 notes，需要时补频数表。设 width_mm、height_mm、dpi 适应目标规格。数据密集、标签长、宽度窄时人工复核并调整。
- 每页生成 PNG、PDF、SVG、灰度图；caption.txt 含编码说明。encoding.json 记录数据版本、字段、面板、范围、颜色、形状、线型、样本量和复跑命令。changes.csv 以测量项为单位，问题事件数不等于异常行数。stats.json 保存原尺度组内描述，points.csv 中 layer 对应 SVG 图层，record 指向 raw.json 中从 1 起的原始记录。快照、规则与代码可独立重跑。
- svgcheck.py 从 SVG 的绘图区边框和原始值重算点位，按线性比例或对数比例比较，允许 0.002 排版点的序列化误差，并核对标记填色、组内形状稳定性、同屏不同组形状区分及共享范围。核验针对本脚本生成的原始 Matplotlib SVG 标记，不分析外部编辑后的任意路径、线段、图注语义或视觉可读性。异常时保留 failure.json，检查版本和字段后在新目录复跑。
