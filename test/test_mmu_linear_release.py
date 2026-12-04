# Happy Hare test harness - a LinearSelector whose carriage itself grips the filament.
#
# On the Flashforge AD5X IFS there is no servo: a cam on the selector carriage presses the
# selected gate's filament against the gear. Half a gate past a gate's offset the cam presses
# nothing, so the filament can be pulled out by hand. 'selector_release_offset' is that
# distance; with 'filament_always_gripped: 0' releasing moves the carriage there and gripping
# moves it back to the gate. HH releases at the end of an unload, as it does with a servo.
#
#   ./venv/bin/python -m unittest test.test_mmu_linear_release
#
# This file may be distributed under the terms of the GNU GPLv3 license.

import logging
import unittest

from test.hh.profiles import Profile
from test.test_mmu_selector import SelectorTestCase, TIP_AT_GATE, FILAMENT_POS_LOADED, FILAMENT_POS_UNLOADED

logging.getLogger().setLevel(logging.CRITICAL)

FILAMENT_UNKNOWN_STATE = -1
FILAMENT_RELEASE_STATE = 0
FILAMENT_DRIVE_STATE = 1
RELEASE_OFFSET = 5.0

LINEAR_SELECTOR = Profile(
    'linear_selector',
    syms={
        'MMU_CUSTOM': True,
        'CHOICE_SELECTOR_TYPE_LINEAR_SELECTOR': True,
        'BOARD_TYPE_MMB_2_0': True,
        'MMU_HAS_SENSOR_SHARED_EXIT': True,
        'PIN_SHARED_EXIT_SENSOR': '^unit0:PC7',  # See CHAMELEON in test/hh/profiles.py
    },
    description='custom four-gate LinearSelector without a servo')


class LinearReleaseCase(SelectorTestCase):

    PROFILE = LINEAR_SELECTOR
    ALWAYS_GRIPPED = False
    OFFSET = RELEASE_OFFSET

    def setUp(self):
        super().setUp()
        self.unit = self.hh.mmu.mmu_unit(0)
        self.unit.filament_always_gripped = self.ALWAYS_GRIPPED
        self.hh.run_gcode('MMU_TEST_CONFIG UNIT=0 selector_release_offset=%s' % self.OFFSET)
        self.selector = self.unit.selector
        self.axis = super().axis(self.unit.name)
        self.assertEqual(self.hh.errors, [], 'setup was not clean')

    def gate_pos(self, gate):
        return self.selector.selector_offsets[gate]


class TestLinearSelectorRelease(LinearReleaseCase):

    def test_select_with_nothing_loaded_leaves_it_released(self):
        # As with a servo: a standalone select drops the grip when nothing is in the extruder
        self.hh.run_gcode('MMU_SELECT GATE=2')
        self.assertEqual(self.hh.errors, [])
        self.assertAlmostEqual(self.axis.carriage, self.gate_pos(2) + RELEASE_OFFSET, places=3)
        self.assertEqual(self.selector.get_filament_grip_state(), FILAMENT_RELEASE_STATE)

    def test_release_and_grip_move_the_carriage(self):
        self.hh.run_gcode('MMU_SELECT GATE=1')
        self.hh.run_gcode('MMU_RELEASE')
        self.assertEqual(self.hh.errors, [])
        self.assertAlmostEqual(self.axis.carriage, self.gate_pos(1) + RELEASE_OFFSET, places=3)
        self.assertEqual(self.selector.get_filament_grip_state(), FILAMENT_RELEASE_STATE)

        self.hh.run_gcode('MMU_GRIP')
        self.assertAlmostEqual(self.axis.carriage, self.gate_pos(1), places=3)
        self.assertEqual(self.selector.get_filament_grip_state(), FILAMENT_DRIVE_STATE)

    def test_last_gate_releases_before_it_at_the_end_of_the_rail(self):
        last = self.hh.mmu.num_gates - 1
        self.selector.p.cad_last_gate_offset = RELEASE_OFFSET - 1. # No room past the last gate
        self.hh.run_gcode('MMU_SELECT GATE=%d' % last)
        self.hh.run_gcode('MMU_RELEASE')
        self.assertEqual(self.hh.errors, [])
        self.assertAlmostEqual(self.axis.carriage, self.gate_pos(last) - RELEASE_OFFSET, places=3)
        self.assertEqual(self.selector.get_filament_grip_state(), FILAMENT_RELEASE_STATE)

    def test_unload_ends_released_and_the_next_load_grips(self):
        gate = 1
        self.hh.place_filament(gate, position=TIP_AT_GATE)
        self.hh.run_gcode('MMU_PRELOAD GATE=%d' % gate)
        self.hh.run_gcode('MMU_SELECT GATE=%d' % gate)
        self.hh.run_gcode('MMU_LOAD')
        self.assertEqual(self.hh.mmu.filament_pos, FILAMENT_POS_LOADED)

        self.hh.run_gcode('MMU_UNLOAD')
        self.assertEqual(self.hh.errors, [])
        self.assertEqual(self.hh.mmu.filament_pos, FILAMENT_POS_UNLOADED)
        self.assertEqual(self.selector.get_filament_grip_state(), FILAMENT_RELEASE_STATE)
        self.assertAlmostEqual(self.axis.carriage, self.gate_pos(gate) + RELEASE_OFFSET, places=3)

        gripped = []
        move_filament = self.hh.mmu.move_filament

        def record(trace, dist, *args, **kwargs):
            if dist and kwargs.get('motor', 'gear') in ('gear', 'gear+extruder'):
                gripped.append(self.selector.get_filament_grip_state() == FILAMENT_DRIVE_STATE
                               or kwargs.get('suppress_grip_change', False))
            result = move_filament(trace, dist, *args, **kwargs)
            if dist and kwargs.get('motor', 'gear') in ('gear', 'gear+extruder'):
                gripped[-1] = self.selector.get_filament_grip_state() == FILAMENT_DRIVE_STATE
            return result

        self.hh.mmu.move_filament = record
        self.hh.run_gcode('MMU_LOAD')
        self.assertEqual(self.hh.errors, [])
        self.assertEqual(self.hh.mmu.filament_pos, FILAMENT_POS_LOADED)
        self.assertTrue(gripped and all(gripped), 'every gear move of the load runs gripped')

    def _extract_moves_after(self, grip_state):
        gate = 1
        self.hh.place_filament(gate, position=TIP_AT_GATE)
        self.hh.run_gcode('MMU_PRELOAD GATE=%d' % gate)
        self.hh.run_gcode('MMU_SELECT GATE=%d' % gate)
        self.hh.run_gcode('MMU_LOAD')
        self.assertEqual(self.hh.mmu.filament_pos, FILAMENT_POS_LOADED)
        if grip_state == FILAMENT_RELEASE_STATE:
            self.selector.filament_release()     # As after a tip or cut that ends released
        else:
            self.selector._grip_state = grip_state  # As after a Klipper restart
        self.assertEqual(self.selector.get_filament_grip_state(), grip_state)
        moves = []
        move_filament = self.hh.mmu.move_filament

        def record(trace, dist, *args, **kwargs):
            moves.append((trace, kwargs.get('motor', 'gear'), self.selector.get_filament_grip_state()))
            return move_filament(trace, dist, *args, **kwargs)

        self.hh.mmu.move_filament = record
        self.hh.run_gcode('MMU_UNLOAD')
        self.assertEqual(self.hh.errors, [])
        self.assertEqual(self.hh.mmu.filament_pos, FILAMENT_POS_UNLOADED)
        return [m for m in moves if m[0] == 'Unloading extruder']

    def test_extruder_unload_grips_again_after_a_release(self):
        # The extruder alone would pull against a carriage that may still press the filament on the gear
        extract = self._extract_moves_after(FILAMENT_RELEASE_STATE)
        self.assertEqual(extract, [('Unloading extruder', 'gear+extruder', FILAMENT_DRIVE_STATE)])

    def test_extruder_unload_grips_again_when_the_grip_is_unknown(self):
        extract = self._extract_moves_after(FILAMENT_UNKNOWN_STATE)
        self.assertEqual(extract, [('Unloading extruder', 'gear+extruder', FILAMENT_DRIVE_STATE)])

    def test_motors_off_forgets_the_grip(self):
        self.hh.run_gcode('MMU_SELECT GATE=1')
        self.hh.run_gcode('MMU_MOTORS_OFF')
        self.assertEqual(self.selector.get_filament_grip_state(), FILAMENT_UNKNOWN_STATE)


class TestLinearSelectorWithoutReleaseOffset(LinearReleaseCase):
    OFFSET = 0

    def test_release_does_not_move(self):
        self.hh.run_gcode('MMU_SELECT GATE=1')
        self.selector.filament_release()
        self.assertAlmostEqual(self.axis.carriage, self.gate_pos(1), places=3)
        self.assertEqual(self.selector.get_filament_grip_state(), FILAMENT_DRIVE_STATE)


class TestLinearSelectorAlwaysGripped(LinearReleaseCase):
    ALWAYS_GRIPPED = True

    def test_release_does_not_move(self):
        self.hh.run_gcode('MMU_SELECT GATE=1')
        self.selector.filament_release()
        self.assertAlmostEqual(self.axis.carriage, self.gate_pos(1), places=3)
        self.assertEqual(self.selector.get_filament_grip_state(), FILAMENT_DRIVE_STATE)


del LinearReleaseCase


if __name__ == '__main__':
    unittest.main()
