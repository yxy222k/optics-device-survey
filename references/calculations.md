# 光学算例复核

在仓库根目录运行，需 Python 3.9 以上版本（含 3.9），只用标准库。推导见 [常用推导式库](formulas.md)。参数名带单位，比例用 0 到 1 的小数，损耗用非负 dB。成功时标准输出为一个 JSON 对象。缺少参数、非有限数或不合法的输入组合会报错并返回退出码 2。下文数值均为模型估算，展示时已取近似值。

```sh
python3 scripts/optics.py --help
python3 scripts/optics.py rolloff --help
python3 -m unittest discover -s tests -p test_optics.py
```

Python 中可用 `from scripts import optics` 导入同名函数。例如 `optics.abbe(offset_mm=25, tilt_urad=5)` 返回字典 `{"error_nm": 125}`。命令行参数去掉前导双连字符后，将连字符换成下划线即可作为关键字参数。

## H · 直圆空芯介质波导

```sh
python3 scripts/optics.py eh11 --diameter-um 2000 --depth-um 1e9 --wavelength-um 1 --wall-index 1.5
python3 scripts/optics.py eh11 --diameter-um 3 --depth-um 16 --wavelength-um 0.6 --wall-index 3.9
```

- 输入内径、单程长度、真空波长和实数壁折射率。第一条对应半径 1 mm、长度 1 km，`one_way_loss_db` 为 1.84962，与论文给出的 1.85 dB/km 一致。[Marcatili 与 Schmeltzer，1964](https://doi.org/10.1002/j.1538-7305.1964.tb04108.x)
- 第二条采用 u₁₁ ≈ 2.405，`alpha_field_per_um` 为 0.0336012 μm⁻¹。长度 h 往返一次，场幅比 exp(−2αh) 为 0.341216，功率比 exp(−4αh) 为 0.116428，`round_trip_loss_db` 为 **9.33941 dB**。若写传递增益，符号为负。
- 仅计 EH11 模的传播泄漏。模型假设空气芯、直且光滑的圆孔、均匀厚介质壁和大孔径近似。第二条的 `radius_over_wavelength` 仅 2.5，适合检查量级和往返系数。真实孔的吸收、锥度、粗糙度、模式激发、底面反射与收集效率需另行验证，不能由此判定可测深度。

## B · 工作带光展量与接收功率上限

```sh
python3 scripts/optics.py etendue --source-diameter-um 1000 --source-na 0.22 --receiver-diameter-um 500 --receiver-na 0.22 --power-mw 120 --band-nm 200 --band-fraction 0.1 --efficiency 0.8
```

`--band-nm` 是工作带宽，`--band-fraction` 是同一光源工作点下工作带内功率占 `--power-mw` 的比例。已知工作带积分功率时可直接输入该功率并显式给 1。若只有全谱总功率，须先取得光谱积分占比，不能按带宽比分摊。效率默认 1，只计尚未包含的透过损耗。

本例工作带功率 12 mW，带平均谱辐亮度 `mean_radiance_mw_mm2_sr_nm` 为 0.50242 mW/(mm²·sr·nm)。空气中圆形端面和圆锥角域均匀填充时，源端与接收端光展量分别为 0.11942 和 0.02986 mm²·sr。两端各用本端直径与 NA，`effective_max_mm2_sr` 取较小者。`received_max_mw` 为 **2.4 mW**，即使扩大接收口径也不超过工作带功率乘效率。实际相空间重叠不完全时会更低。非均匀辐亮度分布需按实际分布积分。

## A · 谱域干涉格距和采样上限

```sh
python3 scripts/optics.py fft --min-nm 500 --max-nm 700 --pitch-nm 0.2
```

分析波段 500–700 nm，蓝端相邻物理像素对应的波长间隔为 0.2 nm。单程深度格距 `bin_um` 为 0.875 μm，矩形窗、Hann 窗的幅度谱 FWHM 约 1.059、1.75 μm。蓝端局部线性近似下 `nyquist_um` 为 312.5 μm，每周期留 3 个采样点时 `three_samples_um` 为 208.33 μm。重采样或补零不增加物理采样上限。若色散非线性显著，需按全段最大相邻波数间隔另算。

`fft` 和 `rolloff` 都使用单程几何深度，`--group-index` 为工作带群折射率，默认 1。介质内结果已完成折算。

## A · 高斯滚降和像素积分

```sh
python3 scripts/optics.py rolloff --wavelength-nm 600 --depth-um 60 --optical-fwhm-nm 1 --pixel-width-nm 1
python3 scripts/optics.py rolloff --wavelength-nm 600 --depth-um 60 --system-fwhm-nm 1
```

假设局部线形可用高斯近似，线宽远小于波长。两例的高斯项幅值减半深度 `gaussian_half_amplitude_um` 均为 79.43 μm。它只对应给定高斯项，未再求乘上像素响应后的半幅点。

- 第一条的光学 FWHM 不含像素积分，可另给像素有效感光宽度对应的谱宽，省略时不额外积分。60 μm 处高斯幅值 0.67333，矩形积分的有符号 `pixel_factor` 为 0.82699，合成幅值 `amplitude` 为 0.55684。
- 第二条的系统 FWHM 已含像素效应，禁止再给 `--pixel-width-nm`。此时 `pixel_factor` 为 1，幅值为 0.67333。两种线宽输入互斥。滚降本身不检查混叠，采样上限用 `fft` 另算。

## C · 高斯回耦

```sh
python3 scripts/optics.py gaussian --wavelength-um 1.55 --mfd-um 10.4 --collimator-mm 10 --focus-mm 20 --defocus-um 100 --tilt-mrad 10
```

空气中理想近轴高斯束，输入模场直径和两镜焦距。焦斑 1/e² 强度直径 20.8 μm，瑞利长度 219.22 μm。共路平面镜单独离焦 100 μm 的功率回耦率 `defocus_efficiency` 为 0.82776，单独倾斜 10 mrad 的 `tilt_efficiency` 为 0.83717。倾角按镜面小角度输入，回程偏转已计入。两项分别给出，未估算联合失配。省略离焦或倾角时相应偏差为 0。

## E · 共路双程插损

```sh
python3 scripts/optics.py loss --device-db 3 --extra-pairs 1 --pair-db 0.25
```

器件单程 3 dB，净新增且未计入标称插损的对接 1 处，每次 0.25 dB。单程损耗 3.25 dB，往返损耗 6.5 dB，`round_trip_power` 为 0.22387。没有额外对接时省略后两个参数。

## F · Abbe 误差

```sh
python3 scripts/optics.py abbe --offset-mm 25 --tilt-urad 5
```

小角度一阶模型。25 mm 离轴与 5 μrad 俯仰产生 `error_nm` 为 125 的有符号误差。离轴或俯仰方向反转时误差反号。
