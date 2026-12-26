# 采购建议的交付前校验

B、C 档先做结构化记录，再用脚本生成摘要。示例是虚构输入，只沿用字段。先读 [B 单品待证](../assets/decision-pending.json) 或 [C 多候选](../assets/decision-example.json)。记录放在报告目录的 `decision.json`，不放在 Skill 目录。脚本只读，依赖 Python 3.9+ 标准库。在 Skill 根目录运行：

```sh
python3 scripts/validate_report.py /path/to/decision.json
```

不能写文件时用 `python3 scripts/validate_report.py -` 从标准输入传同一份 JSON。退出 0 时将输出作为报告的决策摘要，核对正文中的每一个结论。非零时按错误提示纠正数据或降低结论强度，保留真实缺口，不能删掉失败项换取通过。通过只说明已填数据在下列规则内一致。脚本只按支持的模型复算，不执行自由文本公式，无法读取其他正文、验证网址或发现未录入的事实。需另核来源、数值、工况、门槛完整性及合同要求。

涉及原厂接口时按[选配核查](options.md)记录最终交付端。同主机可有多种配置，C 档用不同候选 id 区分标准包与选配组合。中间输出已知但整套能否匹配未知，最终接口事实填 null，缺口写入 blockers。不要把中间接口填作最终接口判失败。B 档只录本次指定配置，其他选件在正文分列。

## 记录

- `mode` 为 B 或 C。B 恰好一个候选，无加权分。C 可以零候选。
- `requirements` 用短键列出全部硬门槛。每项写 `op`（>=、<=、==）、`value`（数值或精确匹配文本）、`unit`（同一单位，类别写 type）、`guarantee`（是否必须书面保证，布尔值）。键名或来源中写明具体波段、工作点和测量面。先完成单位换算。
- 接收功率统一换算为 mW。凡单位为 `mW`，要求和事实都填非负数，门槛另填 `power_role`。接收端填 `received`，光源输出、电功耗等填 `other`。其余单位省略此字段。
- 整套硬预算统一用 `budget_cny`，例如 `{"op":"<=","value":6040,"unit":"CNY","guarantee":true}`。对应事实填满足需求数量的主件、附件及工装等整套含税人民币总价，最多两位小数，未知填 null。价格分档或单件限价另列。
- `candidates` 中每项有唯一 `id`、`state`、`blockers` 文本数组。非通过项必须写出阻断原因、待确认问题或保留理由。正常细审时 `facts` 的键与门槛逐项一致，缺数据用 null，包括不同工作点、无法统一的规格。未细审 skip、纯对照 control 仅 C 档可用，省略 facts 和评分。
- 每个已知事实填 `value, unit, basis, source`。来源须能定位到具体型号、文档页码、图表或测量记录。basis 区分 guaranteed 书面保证、measured 同工况实测、nominal 型号标称、typical 典型、estimated 估计、derived 反算。曲线上的典型值仍填 typical。不同项目的基线不能互用。
- 反算另填 `calc.formula`、`calc.assumptions` 和非空 `calc.inputs` 数组，每项填 name、数值 value、unit、basis、source。先展开上游反算，输入不能再嵌套 derived。反算至多按标称处理，任一输入为典型或估计时结果待证。缺算式或输入时改为 estimated 或 null。不可把理想上限当实际到达值。
- `bound` 可填 upper 或 lower，省略视为同口径点值。上界低于最低要求即失败，上界够高仍待证。下界与最高限值同理。对 == 仅有单侧界时保守待证。失配工况、估计和典型值不作淘汰或放行依据。要求书面保证时，实测或反算不能代替保证，可信极限证明无法达标仍可淘汰。
- 有一项确定不满足填 fail，否则有未知填 pending，全部通过才填 pass。缺口解决后更新事实并重新校验。凡有未关闭的阻断问题都列入 blockers，包括商务和退换条款。
- C 档有 pass 时给出 `weights`，按百分数填正数、合计 100。仅 pass 填齐同名 `scores`，每项为含 points（0–5）和 source 的对象。缺证据写 null，贡献为零且不重分权重。不得拿其他指标替代，短期光强 RMS 缺失不能用指向稳定性打分。可选 `total` 按加权和四舍五入到两位小数。维度不适用时事先统一调整所有候选的权重。
- `recommended` 只能是 pass 的 id 或 null。`action` 选 quote、trial、none 或 order。没有合格候选时推荐必须为空，可先补证。none 时不推荐。order 仅表示建议，要求推荐无阻断且 BOM 完整核价，绝不代表外发或下单授权。

## 光强稳定性评分

- 分钟光强统一用评分键 `intensity_rms_60s`。旧键 `stability`、`rms`、`minute_intensity`、`minute_rms` 等也按 60 s 光强处理。位置稳定、小时漂移另起明确的维度名，例如 `pointing`、`hourly_drift`，不可代分。非分钟时窗用不同键，如 `flux_30s`。
- 用户指定采样率、窗口、工况或使用自定义光强键时，顶层 `score_metrics` 按键声明共同条件，例如 `{"intensity_rms_60s":{"kind":"intensity_rms","window_s":60,"sample_hz":1,"conditions":"同一工位预热后，540–620 nm 样面"}}`。条件中写工作点、测量面、波段及统计方式。没有可用数值时整项 `null`，不重分权重。
- 有效实测或逐台保证的分项在 points、source 旁填 evidence。value_pct 用百分数，0.2 表示 0.2%。下例为模拟实测，来源须能定位原始记录。不同对象、时窗、采样率或工况的指标不得混评。脚本核查声明及候选间的一致性，评分阈值、来源真伪、键名与实际含义仍须按原始材料核对。

```json
{"points":5,"source":"模拟测试单，表 2","evidence":{"kind":"intensity_rms","window_s":60,"sample_hz":1,"conditions":"同一工位预热后，540–620 nm 样面","basis":"measured","value_pct":0.2}}
```

## 光展量反算

均匀满填、空气中圆形端面且模型适用时，接收功率上限事实填 `basis: derived`、`bound: upper` 和 `calc.model: etendue`。calc 还要有 formula、assumptions 和 inputs。inputs 每行沿用上文五字段，按以下六个名称逐一登记，不重复、不混用两端的直径与 NA。

| name | 物理量 | unit |
|---|---|---|
| P | 已积分的源端工作段功率，等于 band_mw | mW |
| T | 此后未计损耗的总透过率，等于 efficiency | 1 |
| d_s、d_r | 源端和接收端有效直径 | um、μm、µm 或 mm |
| NA_s、NA_r | 同一对应端面的数值孔径 | 1 或 NA |

[可运行的模拟记录](../assets/decision-etendue.json)展示完整格式。复算值为 P × T × min(1, (d_r × NA_r / (d_s × NA_s))²)。保留未舍入值，允许浮点尾差 1e−12 相对误差，不能改变门槛判定。旧记录可识别同名六项或 P、eta、Gs、Gr 四项，后一种只能核两端已给光展量的比，单位用 mm²·sr。其他接收模型无法由本脚本复算时保留真实推导并列人工复核，不可借用模型或把理论值填成实测。

## 数值与报价核对

以下三个数组必填，无相应内容用 []。有相关结论就逐项录入。

- `comparisons` 逐项登记已报告的可比倍数，包括条件演算和单列的匿名对照。脚本复核两端相除并输出左减右的差值。每组 left / right 取同指标、同波段、同面、同单位、同工况（含统计口径）。同一条件用完全一致的文字。单点用 [λ, λ]。ratio 为左除右，四舍五入至两位。不能统一就删除**倍数结论**，在正文保留原数值与不可比原因，不随意改标签。
- `power_checks` 逐项填 id、源工作段功率 band_mw、同带接收功率 received_mw、其间总透过率 efficiency（0–1）。每条非空 `received` 事实必须恰好有一条核查记录，`id` 对应候选，`fact` 对应门槛键，`received_mw` 与事实数值相等。待证、淘汰候选有数据时也要核对。门槛外的辅助核查省略 `fact`。判断 received_mw ≤ band_mw × efficiency，上述反算从 calc.inputs 自动复算。其他适用均匀模型的辅助核查，可在 power_checks 行内加 `"geometry":{"source_diameter_um":300,"source_na":0.2,"receiver_diameter_um":100,"receiver_na":0.1}` 自动检查上限，直径均为 μm。未给几何数据时标为未核光展量。带宽和带内占比的推导仍要用 [etendue 命令](calculations.md) 独立核对。对临界值使用未向上舍入的功率。
- 只有接收端同工况实测或逐台书面保证、源功率未知时，可将 `band_mw` 和 `efficiency` 同时填 null，如 `{"id":"Demo-D","fact":"band_power","band_mw":null,"received_mw":0.5,"efficiency":null}`。须绑定 `measured` 或 `guaranteed`，省略 geometry。摘要标明未核能量上限。仅有逐台保证而源功率未知时可补证或借测，不可据此直接下单。仅有实测仍不能满足书面保证要求。
- `bom` 按推荐方案填 item、正整数 qty，已核实含税人民币单价填 unit_cny 和 source（来源及日期），待询价填 null。估价另列，不得计入。可选 total_cny 仅在全部已核价时出现。脚本无法判断物料是否漏列，另核转接件、控制器、线缆和工装。
- `order` 的主件 `item` 须与 `recommended` 完全一致。套件主件名称不同可明确标注归属，例如 `{"item":"Kit-001","main_for":"Demo-A","qty":1,"unit_cny":6000,"source":"模拟含税报价 A-01，2026-01-01"}`。下单 BOM 不得包含其他候选 id，附件不填 `main_for`。
- 设有 `budget_cny` 且有推荐时，推荐事实填整套含税确价，已核小计不得超过该价及预算。BOM 全部核价后逐行按数量汇总，必须与该事实一致，即使未填写 `total_cny` 也会校验。

同口径比值示例，假设两项均有匹配的候选：

```json
{
  "left": {"id":"Demo-A","value":0.6,"band_nm":[520,540],"plane":"接收端","unit":"mW","conditions":"同一光路实测","source":"模拟记录 1"},
  "right":{"id":"Demo-B","value":0.5,"band_nm":[520,540],"plane":"接收端","unit":"mW","conditions":"同一光路实测","source":"模拟记录 2"},
  "ratio":1.2
}
```
