"""calibration_hint: a unit with its own way to calibrate says so in the
'Calibration steps are not complete' warning."""
import logging
import unittest

CALIBRATED_ESSENTIAL = 0b01111     # mmu_constants; importing extras here breaks the harness
from test.hh import session

logging.getLogger().setLevel(logging.CRITICAL)


class CalibrationHintTestCase(unittest.TestCase):
    def setUp(self):
        self.hh = session('boxturtle')
        self.hh.boot()
        self.unit = u = self.hh.mmu.mmu_unit(0)
        # Gate 0's gear uncalibrated, and required
        u.p.skip_cal_rotation_distance = 0
        u.p.autotune_rotation_distance = 0
        u.calibrator.rotation_distances[0] = -1
        u.calibrator.mark_not_calibrated(0b00001)

    def tearDown(self):
        self.hh.close()

    def warning(self):
        before = len(self.hh.errors)
        blocked = self.unit.calibrator.check_if_not_calibrated(CALIBRATED_ESSENTIAL)
        self.assertTrue(blocked)
        new = self.hh.errors[before:]
        self.assertEqual(len(new), 1, new)
        return new[0]

    def test_no_hint_by_default(self):
        self.assertEqual(self.unit.p.calibration_hint, '')
        msg = self.warning()
        self.assertIn("Calibration steps are not complete", msg)
        self.assertFalse(msg.rstrip().endswith("\n"))

    def test_the_hint_ends_the_warning(self):
        self.unit.p.calibration_hint = "On this unit: run MY_CALIBRATE"
        msg = self.warning()
        self.assertIn("Calibration steps are not complete", msg)
        self.assertTrue(msg.rstrip().endswith("On this unit: run MY_CALIBRATE"), msg)


if __name__ == '__main__':
    unittest.main()
