# optics-device-survey

光学与检测硬件的选型调研 skill，用于 Claude Code / DeepSeek Harness 等能读 `SKILL.md` 的 agent。

**一句话**：从测量任务反推硬门槛 → 联网收候选 → 逐项体检原厂资料 → 口径归一化 → 硬门槛先于打分 → 带证据链的报告与询价清单。

选型翻车几乎从来不是"主指标没看"，而是主指标之外的东西：分光比选对了但某一面是裸玻璃；电控件参数全达标但 SDK 只有 .NET；光谱仪标称波段够用、实际处理段窄一截。所以这个 skill 的重心不在"找参数最好的"，而在把标称值之外的隐藏成本挖出来，并且让每个数字都能回答"这是原厂 datasheet 上的，还是代理页上脑补的"。

## 适用 / 不适用

**适用**：任何光学或检测硬件的选、买、换、比价、尽调——光谱仪、相机、物镜、镜头、光源、激光器、分束镜、滤光片、镀膜件、位移台、压电台、干涉仪、电控光阑、载物台、光纤与无源器件、笼式与机械件、采集卡、商业软件授权；也包括测头 / 标定装置这类小系统的多件 BOM，以及定制样品、流片、加工服务的渠道调研。

**不适用**：开源库 / 框架选型；算法或处理参数（窗函数、滤波、重采样、阈值）的取舍；已有设备的故障排查。

## 三档产出

| 档 | 触发问句 | 产出 |
|---|---|---|
| A 快速判断 | "XX 够不够用""这个参数什么意思""要不要换成 XX" | 需求卡两行 + 指标推导（有实数时给代入过程，缺数据写界限）+ 至多 3 条该类器件要领，不搜候选 |
| B 单品尽调 | 明确要审查一个指定型号 | 在 A 的基础上加逐项体检（含选项族核对）、询价问题、采购建议与验收表，跳过候选收集与打分 |
| C 完整调研 | 要从零选一件 / 一套 | 八步全做 |

## 八步流程

1. **需求卡** —— 测量任务、接入的现有系统、预算与交期（写成假设 + 敏感性，不阻塞）、地域渠道、新建还是替换、自建还是成品；多件子系统先做误差预算，指出哪 1–2 件决定性能。
2. **指标推导** —— 不照抄用户口头参数，从测量任务自己算一遍门槛，列成硬门槛表（指标 / 门槛值 / 推导依据 / 一票否决 or 可打分）；口径（单程双程、FFT 格距还是加窗 FWHM、空气还是介质内）必须写在旁边。
3. **候选收集与筛选** —— 原厂优先，参数一律回原厂 datasheet；门槛状态用 ✅ 已证满足 / ❌ 已证不满足 / ⚠ 待证，不推荐不排名 / ➖ 未细审 / 🔁 过渡对照。
4. **逐项体检** —— 按器件类别过清单，每条标证据等级：✅ 实测/曲线、📄 标称、🧮 反算（必须写算式）、💬 口头/估计、❓ 缺失；同一参数多来源冲突时两个都列。
5. **口径归一化** —— 打分前把厂家数字折算到你的工作点：拿 étendue 换功率、拿带宽/时间换信噪、拿工作点换精度。
6. **打分** —— 先过硬门槛再打分，门槛不过不许用高分捞回来；维度与权重可按场景调，调了要写理由。
7. **询价前要问掉的问题** —— 按收件人分组成表，标阻断性；定制件固定追问 NRE、模具归属、第二批单价。
8. **采购建议与验收** —— 建议动作、BOM（转接件/控制器/线缆/工装是最常漏的）、自建 vs 成品的真实代价、验收表（数值 + 处置，不写"看是否正常"）。

## 计算和报告校验

在 Skill 根目录运行，Python 3.9+，只用标准库。示例数据为模拟值。

```sh
python3 scripts/optics.py --help
python3 scripts/optics.py eh11 --diameter-um 3 --depth-um 16 --wavelength-um 0.6 --wall-index 3.9
python3 scripts/validate_report.py assets/decision-pending.json
python3 scripts/validate_report.py assets/decision-example.json
python3 scripts/validate_report.py assets/decision-etendue.json
python3 -B evals/pressure.py
python3 -m unittest discover -s tests -v
```

- [光学计算](references/calculations.md)覆盖采样与滚降、光展量、高斯回耦、共路插损、Abbe 误差和 EH11 传播。旧版把场衰减系数直接用于功率，低估了 dB 损耗。上述算例的往返传播损耗应为 **9.339 dB**。以前据此做过的临界判断应重新核算。实际孔形、材料与耦合需要独立验证。
- [光源取证](references/source-evidence.md)逐端核查工作段、包层、角分布、表注与原始曲线。接收功率上限可用具名输入复算，分钟光强评分要绑定同工况统计证据。
- [决策记录](references/decision-check.md)为 B/C 档生成可复核摘要。典型值和理想上限不能证明最低保证，未通过门槛不得排名。校验器只核对所录数据，不验证商业承诺、原厂资料真伪或正文中未登记的声明。生成建议不会发信或下单。
- [评测与计分](evals/README.md)含 20 道离线题及单列的联网光源题。评审时复算原始数据、核对比较口径和证据充分性。用 `python3 evals/grade.py light-source-live --prompt` 只输出题面。用 `evals/summary.py` 统计必须项、禁止项和物理计算复核结果，五组压力测试单列。历史得分与自动化测试结果分开报告。
- 安装到支持 SKILL.md 的工具时，将 `SKILL.md`、`references/`、`assets/`、`scripts/` 放在同一个 `optics-device-survey/` 目录。运行时无需测试题和版本历史。已有自定义基线请先保留，项目事实按项目隔离，不写回公共清单。

## 文件结构

```
SKILL.md                              主流程
scripts/                              optics.py 光学计算与 validate_report.py 决策校验
tests/                                Python 标准库回归测试
evals/                                离线题、联网光源题和人工评审记录校验
references/calculations.md             命令参数、假设与算例
references/decision-check.md           B/C 档数据约定
assets/decision-*.json                 可运行的模拟决策记录
references/checklists-by-category.md   11 类器件审查清单：通用 / 光谱仪 / 相机 / 物镜镜头 / 光源 /
                                       分束滤光镀膜件 / 位移台电控件 / 机械笼式件 / 光纤与无源器件 /
                                       软件授权 / 定制加工与服务采购（按"真被坑过"排序）
references/formulas.md                推导式库与口径协议：谱域干涉深度谱、辐射度学与 étendue、
                                       单模光纤高斯耦合、寄生腔与固定峰、dB 与双程、误差预算、
                                       成像采样、Planck 与空芯波导损耗
references/lab-baseline.template.md   项目设备基线模板：应用背景、现有件、数据口径、报告落盘
assets/report-template.md             报告模板，小节与八步一一对应
assets/rfq-email-template.md          询价邮件骨架
```

## 安装示例

首次安装到 Claude Code 或 DeepSeek Harness 时，可在仓库根目录用 PowerShell 选择其中一个目标。目标目录存在时先检查已有文件。

```powershell
$target = Join-Path $env:USERPROFILE '.claude/skills/optics-device-survey'
# $target = Join-Path $env:DSH_HOME 'skills/optics-device-survey'
New-Item -ItemType Directory -Path $target -ErrorAction Stop
Copy-Item -Path SKILL.md,references,assets,scripts -Destination $target -Recurse
```

## 来历

2026-08 编写；2026-08-21 经三轮审计重写（自审 + 多视角评审 + 反驳者核验，一次约 15 个 agent），2026-09-17 更新分类清单。内部真实用过 5 次，其中只有 2 次是纯器件选型，所以才把产出分成三档——完整调研并不总是值得。

两个来自修改过程的提醒：

- 审计抓到的两个 P0 错误都是重写时**新引入**的（一个分母取错、一个 dB 与滚降深度换算错），而不是原稿留下的。改这个 skill 时，凡自己新写的物理句——系数、口径、dB 换算、分母取什么——都要独立代数复算一遍，或交给一个专门的物理审查者。
- `references/lab-baseline.template.md` 只是模板，里面的波段、峰位、型号都是占位符。填基线时必须来自项目自己的文档；把别处系统的数值顺手抄进来是这个 skill 最容易发生也最难发现的错误。

## License

未附许可证，默认保留所有权利；要复用请自行添加一份（MIT / CC BY 4.0 都适用）。
