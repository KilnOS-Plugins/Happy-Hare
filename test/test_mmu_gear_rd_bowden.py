# Happy Hare test harness - what a gear rotation_distance change does to calibrated bowden lengths.
#
# A calibrated bowden length is rescaled when the rotation_distance it was measured with changes, so
# it stays the same physical length. A bowden length shared by all gates only follows a
# rotation_distance shared by all gates: rescaling it by each gate's own change compounded.
#
#   ./venv/bin/python -m unittest test.test_mmu_gear_rd_bowden
#
# This file may be distributed under the terms of the GNU GPLv3 license.

import logging
import unittest

from test.hh import profiles, session

logging.getLogger().setLevel(logging.CRITICAL)


class GearRdBowden(unittest.TestCase):

    def setUp(self):
        self.hh = session(profiles.get('ercf_vvd'))
        self.hh.boot(calibrate=True)
        self.addCleanup(self.hh.close)
        self.unit = self.hh.mmu.mmu_unit(0)
        self.cal = self.unit.calibrator

    def setup(self, variable_rds, variable_bowdens, bowden=600.):
        self.unit.variable_rotation_distances = variable_rds
        self.unit.variable_bowden_lengths = variable_bowdens
        for g in range(self.unit.num_gates):
            self.cal.rotation_distances[g] = 4.5
        if variable_bowdens:
            for g in range(self.unit.num_gates):
                self.cal.update_bowden_length(bowden, gate=g)
        else:
            self.cal.update_bowden_length(bowden, gate=0)

    def bowdens(self):
        return [self.cal.get_bowden_length(g) for g in range(self.unit.num_gates)]

    def test_shared_bowden_kept_for_each_gates_own_rd(self):
        self.setup(variable_rds=True, variable_bowdens=False)
        for g, rd in enumerate([4.7129, 4.8269, 4.7806, 4.7705]):
            self.cal.update_gear_rd(rd, gate=g)
        self.assertEqual(self.bowdens(), [600.] * self.unit.num_gates)

    def test_shared_bowden_follows_a_shared_rd(self):
        self.setup(variable_rds=False, variable_bowdens=False)
        self.cal.update_gear_rd(4.8, gate=0)
        self.assertEqual(self.bowdens(), [round(600. * 4.5 / 4.8, 1)] * self.unit.num_gates)

    def test_own_bowden_follows_its_own_rd(self):
        self.setup(variable_rds=True, variable_bowdens=True)
        self.cal.update_gear_rd(4.8, gate=1)
        expect = [600.] * self.unit.num_gates
        expect[1] = round(600. * 4.5 / 4.8, 1)
        self.assertEqual(self.bowdens(), expect)

    def test_all_bowdens_follow_a_shared_rd(self):
        self.setup(variable_rds=False, variable_bowdens=True)
        self.cal.update_gear_rd(4.8, gate=1)
        self.assertEqual(self.bowdens(), [round(600. * 4.5 / 4.8, 1)] * self.unit.num_gates)


if __name__ == '__main__':
    unittest.main()
