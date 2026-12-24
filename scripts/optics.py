"""可复算的光学估算。各子命令的模型边界和例子见 references/calculations.md。"""

import argparse
from functools import wraps
from inspect import Parameter, signature
import json
from math import exp, isfinite, log, pi, sin, sqrt


def _checked(func):
    """命令行与 Python 调用共用有限数检查，避免输出非法 JSON 数值。"""
    params = signature(func)

    @wraps(func)
    def evaluate(*args, **kwargs):
        inputs = params.bind(*args, **kwargs)
        try:
            for name, value in inputs.arguments.items():
                if value is None and params.parameters[name].default is None:
                    continue
                if type(value) not in (int, float) or not isfinite(value):
                    raise ValueError(f"{name} 必须是有限数")
            result = func(*args, **kwargs)
            if not all(isfinite(v) for v in result.values()):
                raise ValueError("结果超出浮点范围，请检查单位和量级")
            return result
        except ArithmeticError as error:
            raise ValueError("计算超出浮点范围，请检查单位和量级") from error

    return evaluate


@_checked
def eh11(diameter_um, depth_um, wavelength_um, wall_index):
    """理想直圆空芯介质波导 EH11 模的传播损耗，输入内径与单程长度。"""
    if min(diameter_um, wavelength_um) <= 0 or depth_um < 0 or wall_index <= 1:
        raise ValueError("内径和波长须为正，深度须非负，实数壁折射率须大于 1")
    radius = diameter_um / 2
    ratio = 2.405 * wavelength_um / (2 * pi * radius)
    if ratio >= 1:
        raise ValueError("u₁₁ λ/(2πa) ≥ 1，超出大孔径近似适用范围")
    n2 = wall_index ** 2
    alpha = ratio ** 2 / radius * (n2 + 1) / (2 * sqrt(n2 - 1))
    # α 是场衰减系数。直接从指数求 dB，避免长路径下 log(0)。
    exponent = alpha * depth_um
    loss_db = 20 * exponent / log(10)
    return dict(alpha_field_per_um=alpha, radius_over_wavelength=radius / wavelength_um,
                one_way_loss_db=loss_db, round_trip_loss_db=2 * loss_db,
                round_trip_field=exp(-2 * exponent), round_trip_power=exp(-4 * exponent))


@_checked
def etendue(source_diameter_um, source_na, receiver_diameter_um, receiver_na,
            power_mw, band_nm, band_fraction, efficiency=1.0):
    """空气中均匀辐亮度圆源的光展量与功率上限，工作带功率占比须显式给出。"""
    if min(source_diameter_um, receiver_diameter_um, band_nm) <= 0 or power_mw < 0:
        raise ValueError("直径和工作带宽须为正，源功率须非负")
    if not (0 < source_na <= 1 and 0 < receiver_na <= 1):
        raise ValueError("空气中源端和接收端的 NA 须在 (0, 1] 内")
    if not (0 <= band_fraction <= 1 and 0 <= efficiency <= 1):
        raise ValueError("工作带功率占比和效率须在 [0, 1] 内")

    def capacity(diameter_um, na):
        return (pi * (diameter_um / 2000) * na) ** 2

    source = capacity(source_diameter_um, source_na)
    receiver = capacity(receiver_diameter_um, receiver_na)
    effective = min(source, receiver)
    in_band = power_mw * band_fraction
    return dict(source_mm2_sr=source, receiver_mm2_sr=receiver, effective_max_mm2_sr=effective,
                band_power_mw=in_band, mean_radiance_mw_mm2_sr_nm=in_band / source / band_nm,
                received_max_mw=in_band * efficiency * (effective / source))


@_checked
def fft(min_nm, max_nm, pitch_nm, group_index=1.0):
    """谱域干涉单程几何深度格距、幅度谱峰宽与蓝端采样上限。"""
    if min(min_nm, pitch_nm, group_index) <= 0 or max_nm <= min_nm:
        raise ValueError("须满足 0 < min_nm < max_nm，物理像素谱间距和群折射率须为正")
    if pitch_nm > max_nm - min_nm:
        raise ValueError("分析波段内不足一个物理像素谱间距")
    spacing = min_nm * max_nm / (max_nm - min_nm) / (2000 * group_index)
    nyquist = min_nm ** 2 / pitch_nm / (4000 * group_index)
    return dict(bin_um=spacing, rectangular_fwhm_um=1.21 * spacing, hann_fwhm_um=2 * spacing,
                nyquist_um=nyquist, three_samples_um=nyquist * (2 / 3))


@_checked
def rolloff(wavelength_nm, depth_um, optical_fwhm_nm=None, system_fwhm_nm=None,
            pixel_width_nm=None, group_index=1.0):
    """高斯线形的幅值滚降。光学与系统 FWHM 二选一，系统线宽已含像素。"""
    if (optical_fwhm_nm is None) == (system_fwhm_nm is None):
        raise ValueError("须指定且仅指定一个 optical_fwhm_nm 或 system_fwhm_nm")
    if system_fwhm_nm is not None and pixel_width_nm is not None:
        raise ValueError("系统线宽已经包含像素积分，不可再指定 pixel_width_nm")
    width = optical_fwhm_nm if optical_fwhm_nm is not None else system_fwhm_nm
    if not 0 < width < wavelength_nm or group_index <= 0 or depth_um < 0:
        raise ValueError("须满足 0 < FWHM < 波长，群折射率须为正，深度须非负")
    scale = wavelength_nm ** 2 / (1000 * group_index)
    half = log(2) / pi * scale / width
    envelope = exp(-log(2) * (depth_um / half) ** 2)
    factor = 1.0
    if pixel_width_nm is not None:
        if not 0 < pixel_width_nm < wavelength_nm:
            raise ValueError("像素有效谱宽须为正且小于波长")
        x = 2 * pi * depth_um * pixel_width_nm / scale
        factor = sin(x) / x if x else 1.0
    return dict(gaussian_half_amplitude_um=half, gaussian_amplitude=envelope,
                pixel_factor=factor, amplitude=envelope * abs(factor))


@_checked
def gaussian(wavelength_um, mfd_um, collimator_mm, focus_mm, defocus_um=0.0, tilt_mrad=0.0):
    """空气中理想高斯束共路回耦，分别计算单独离焦与单独镜面倾斜。"""
    if min(wavelength_um, mfd_um, collimator_mm, focus_mm) <= 0:
        raise ValueError("波长、模场直径与焦距须为正")
    waist = mfd_um / 2 * (focus_mm / collimator_mm)
    divergence = wavelength_um / (pi * waist)
    fiber_angle = 2 * wavelength_um / (pi * mfd_um)
    if max(divergence, fiber_angle) >= 1 or abs(tilt_mrad) >= 500 * pi:
        raise ValueError("发散角或镜面倾角超出空气中近轴模型范围")
    rayleigh = pi * waist ** 2 / wavelength_um
    return dict(collimated_diameter_mm=2 * collimator_mm * fiber_angle,
                spot_diameter_um=2 * waist, effective_na=divergence, rayleigh_um=rayleigh,
                half_tilt_mrad=500 * divergence * sqrt(log(2)),
                defocus_efficiency=1 / (1 + (defocus_um / rayleigh) ** 2),
                tilt_efficiency=exp(-(2 * tilt_mrad / (1000 * divergence)) ** 2))


@_checked
def loss(device_db, extra_pairs=0, pair_db=None):
    """单程插损加净新增的未计入对接损耗，输出往返插损与功率比。"""
    if device_db < 0 or type(extra_pairs) is not int or extra_pairs < 0:
        raise ValueError("单程插损须非负，额外对接数须为非负整数")
    if (extra_pairs > 0) != (pair_db is not None) or (pair_db is not None and pair_db < 0):
        raise ValueError("有额外对接时须同时给出正整数对接数和非负的每次对接损耗")
    total = device_db + extra_pairs * (pair_db or 0.0)
    return dict(one_way_loss_db=total, round_trip_loss_db=2 * total,
                one_way_power=10 ** (-total / 10), round_trip_power=10 ** (-total / 5))


@_checked
def abbe(offset_mm, tilt_urad):
    """小角度一阶 Abbe 误差，保留离轴距离与角度的符号。"""
    if abs(tilt_urad) >= 500000 * pi:
        raise ValueError("俯仰角超出小角度模型范围")
    return dict(error_nm=offset_mm * tilt_urad)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(required=True)
    for func in (eh11, etendue, fft, rolloff, gaussian, loss, abbe):
        cmd = commands.add_parser(func.__name__, description=func.__doc__, help=func.__doc__,
                                  allow_abbrev=False)
        cmd.set_defaults(run=func)
        for name, param in signature(func).parameters.items():
            required = param.default is Parameter.empty
            cmd.add_argument("--" + name.replace("_", "-"), required=required,
                             type=int if name == "extra_pairs" else float,
                             default=None if required else param.default)
    args = vars(parser.parse_args())
    run = args.pop("run")
    try:
        print(json.dumps(run(**args), allow_nan=False))
    except ValueError as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
