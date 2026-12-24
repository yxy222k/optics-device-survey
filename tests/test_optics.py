"""公共算例、物理边界与命令行契约。"""

import json
from math import inf, log10, nan, pi
from pathlib import Path
import subprocess
import sys
import unittest

from scripts import optics


class OpticsTests(unittest.TestCase):
    def test_marcatili_1964_glass_one_km(self):
        result = optics.eh11(2000, 1e9, 1, 1.5)
        self.assertAlmostEqual(result["one_way_loss_db"], 1.85, places=2)

    def test_eh11_field_and_power(self):
        result = optics.eh11(3, 16, 0.6, 3.9)
        self.assertAlmostEqual(result["alpha_field_per_um"], 0.0336012264)
        self.assertAlmostEqual(result["round_trip_loss_db"], 9.339, places=3)
        self.assertAlmostEqual(result["round_trip_power"], result["round_trip_field"] ** 2)
        self.assertAlmostEqual(result["round_trip_loss_db"], -20 * log10(result["round_trip_field"]))
        self.assertAlmostEqual(result["round_trip_loss_db"], -10 * log10(result["round_trip_power"]))
        self.assertAlmostEqual(optics.eh11(6, 16, 0.6, 3.9)["round_trip_loss_db"],
                               result["round_trip_loss_db"] / 8)
        self.assertEqual(optics.eh11(3, 0, 0.6, 3.9)["round_trip_power"], 1)

    def test_receiver_limited(self):
        result = optics.etendue(1000, 0.22, 500, 0.22, 120, 200, 0.1, 0.8)
        self.assertAlmostEqual(result["source_mm2_sr"], 0.1194222133)
        self.assertAlmostEqual(result["mean_radiance_mw_mm2_sr_nm"], 0.5024190924)
        self.assertEqual(result["effective_max_mm2_sr"], result["receiver_mm2_sr"])
        self.assertAlmostEqual(result["received_max_mw"], 2.4)

    def test_source_limited_and_zero_power(self):
        for fraction, efficiency in ((0.1, 0.8), (1, 1), (0, 1), (1, 0)):
            result = optics.etendue(1000, 0.22, 2000, 0.4, 120, 200, fraction, efficiency)
            self.assertEqual(result["effective_max_mm2_sr"], result["source_mm2_sr"])
            self.assertEqual(result["received_max_mw"], 120 * fraction * efficiency)

    def test_bandwidth_and_pitch_have_separate_effects(self):
        air = optics.fft(500, 700, 0.2)
        self.assertEqual(air["bin_um"], 0.875)
        self.assertEqual(air["hann_fwhm_um"], 1.75)
        self.assertEqual(air["nyquist_um"], 312.5)
        finer = optics.fft(500, 700, 0.1)
        self.assertEqual(finer["bin_um"], air["bin_um"])
        self.assertEqual(finer["nyquist_um"], 2 * air["nyquist_um"])
        for key, value in optics.fft(500, 700, 0.2, 1.5).items():
            self.assertAlmostEqual(value, air[key] / 1.5)

    def test_rolloff_half_and_zero_depth(self):
        zero = optics.rolloff(600, 0, optical_fwhm_nm=1, pixel_width_nm=1)
        self.assertEqual(zero["amplitude"], 1)
        self.assertAlmostEqual(zero["gaussian_half_amplitude_um"], 79.42881605)
        half = optics.rolloff(600, 79.42881605 / 1.5, system_fwhm_nm=1, group_index=1.5)
        self.assertAlmostEqual(half["amplitude"], 0.5)
        self.assertEqual(half["pixel_factor"], 1)

    def test_pixel_integration(self):
        result = optics.rolloff(600, 90, optical_fwhm_nm=1, pixel_width_nm=1)
        self.assertAlmostEqual(result["pixel_factor"], 2 / pi)
        self.assertAlmostEqual(result["amplitude"], result["gaussian_amplitude"] * 2 / pi)

    def test_gaussian_half_efficiencies(self):
        beam = optics.gaussian(1.55, 10.4, 10, 20)
        self.assertAlmostEqual(beam["spot_diameter_um"], 20.8)
        self.assertAlmostEqual(beam["rayleigh_um"], 219.2223622)
        self.assertEqual(beam["tilt_efficiency"], 1)
        result = optics.gaussian(1.55, 10.4, 10, 20, -219.2223622, 19.74836844)
        self.assertAlmostEqual(result["defocus_efficiency"], 0.5)
        self.assertAlmostEqual(result["tilt_efficiency"], 0.5)

    def test_round_trip_and_abbe(self):
        self.assertEqual(optics.loss(10)["round_trip_power"], 0.01)
        result = optics.loss(3, 1, 0.25)
        self.assertEqual(result["round_trip_loss_db"], 6.5)
        self.assertAlmostEqual(result["round_trip_power"], result["one_way_power"] ** 2)
        self.assertEqual(optics.abbe(25, -5)["error_nm"], -125)

    def test_invalid_inputs(self):
        for func, args in (
            (optics.eh11, (0, 16, 0.6, 3.9)), (optics.eh11, (3, 16, 0.6, 1)),
            (optics.eh11, (3, -1, 0.6, 3.9)), (optics.eh11, (0.1, 1, 1, 1.5)),
            (optics.etendue, (1, 1.1, 1, 1, 1, 1, 0.1)),
            (optics.etendue, (1, 1, 1, 1, 1, 1, -0.1)),
            (optics.etendue, (1, 1, 1, 1, 1, 1, 0.1, 1.1)),
            (optics.fft, (700, 500, 0.2)), (optics.fft, (500, 700, 0.2, 0)),
            (optics.rolloff, (600, 60)), (optics.rolloff, (600, 60, 1, 1)),
            (optics.rolloff, (600, 60, None, 1, 1)), (optics.rolloff, (600, 60, 0)),
            (optics.gaussian, (1.55, 10.4, 0, 10)), (optics.loss, (1, 1.5, 0.2)),
            (optics.loss, (1, 1)), (optics.loss, (1, 0, 0.25)), (optics.loss, (-1,)),
            (optics.abbe, (nan, 0)), (optics.abbe, (0, inf)), (optics.abbe, (1e308, 5)),
        ):
            with self.subTest(func=func.__name__, args=args), self.assertRaises(ValueError):
                func(*args)

    def test_cli_json_and_failure_status(self):
        script = Path(__file__).resolve().parents[1] / "scripts" / "optics.py"

        def run(*args):
            return subprocess.run([sys.executable, str(script), *args], text=True, capture_output=True)

        ok = run("abbe", "--offset-mm", "25", "--tilt-urad", "5")
        self.assertEqual(ok.returncode, 0, ok.stderr)
        self.assertEqual(json.loads(ok.stdout), {"error_nm": 125})
        no_fraction = run("etendue", "--source-diameter-um", "1000", "--source-na", "0.22",
                          "--receiver-diameter-um", "500", "--receiver-na", "0.22",
                          "--power-mw", "120", "--band-nm", "200")
        self.assertIn("--band-fraction", no_fraction.stderr)
        for error in (no_fraction, run("abbe", "--offset-mm", "nan", "--tilt-urad", "5")):
            self.assertEqual(error.returncode, 2)
            self.assertEqual(error.stdout, "")
            self.assertNotIn("Traceback", error.stderr)
