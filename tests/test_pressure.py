"""Test the public pressure suite and ensure unrelated failures cannot pass it."""
import unittest
from unittest.mock import patch

from evals import pressure


class PressureTests(unittest.TestCase):
    def test_controls(self):
        suite = dict(pressure.controls())
        self.assertEqual(set(suite), {"conservation", "wrong-etendue", "stability-proxy",
                                     "guarantee-only", "measured-only"})
        for name, checks in suite.items():
            for record, expected, reason in checks:
                with self.subTest(name=name, expected=expected):
                    self.assertIsNone(pressure.check(record, expected, reason))

    def test_diagnostic_required(self):
        # A parse error is not evidence that the optical calculation was checked.
        self.assertIsNotNone(pressure.check({}, 1, "光展量"))
        self.assertIsNotNone(pressure.check(pressure.example(), 0, "未核能量上限"))

    def test_exit_on_mismatch(self):
        with patch.object(pressure, "controls", return_value=[("bad", [({}, 0, "通过")])]), \
                patch("builtins.print"):
            self.assertEqual(pressure.main(), 1)
