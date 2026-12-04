# Happy Hare test harness - a cut on a cold extruder.
#
# A blade after the extruder gears cuts cold filament as well as hot, and the strand above the
# cut comes out of the extruder with the gear and extruder moving together, a move that needs no
# heat. A cutting macro that moves the extruder only when it can extrude says so with
# 'cold_cut'; HH then neither heats before the cut nor for the extraction, as long as a short
# synced pull moves the encoder (the cut freed the filament). If it doesn't, or the cut can't be
# checked, HH heats as before. Tip forming always heats.
#
#   ./venv/bin/python -m unittest test.test_mmu_cut_cold
#
# This file may be distributed under the terms of the GNU GPLv3 license.

import logging
import unittest

from test.hh import profiles, session

logging.getLogger().setLevel(logging.CRITICAL)

FILAMENT_POS_UNLOADED = 0
CUT_MACROS = ('_MMU_CUT_TIP', '_CUT_TIP_MOVE_TO_CUTTER_PIN', '_CUT_TIP_DO_CUT_MOTION',
              '_CUT_TIP_GANTRY_SERVO_DOWN', '_CUT_TIP_GANTRY_SERVO_UP')
CHECK_MOVE = 'Checking the cold cut freed the filament'

PROFILE = profiles.get('ercf_vvd').derive('ercf_vvd_cutter', syms={'MMU_HAS_TOOLHEAD_CUTTER': True})


def _heater_commands(lines):
    return [l for l in lines if l.split()[0] in ('M104', 'M109', 'SET_HEATER_TEMPERATURE', 'TEMPERATURE_WAIT')]


class CutColdTestCase(unittest.TestCase):

    def setUp(self):
        self.hh = session(PROFILE)
        self.hh.boot(calibrate=True)
        self.addCleanup(self.hh.close)
        self.assertEqual(self.hh.errors, [], 'bootup was not clean')
        self.mmu = self.hh.mmu
        for name in CUT_MACROS:
            self.hh.printer.harness_macro_effects[name] = lambda macro, gcmd: macro.run_body(gcmd)
        self.hh.place_filament(0, position=-100.0)
        self.hh.run_gcode('MMU_PRELOAD GATE=0')
        self.hh.heat_extruder(220)
        self.mmu.select_gate(0)
        self.hh.run_gcode('MMU_LOAD')
        self.assertEqual(self.hh.errors, [], 'load was not clean')
        self.heater = self.hh.printer.lookup_object('extruder').heater
        self.cut_vars = self.hh.printer.lookup_object('gcode_macro _MMU_CUT_TIP_VARS').variables
        self.moves = []
        move_filament = self.mmu.move_filament

        def record(trace, dist, *args, **kwargs):
            result = move_filament(trace, dist, *args, **kwargs)
            if trace:
                self.moves.append((trace, round(dist, 2), kwargs.get('motor')))
            return result

        self.mmu.move_filament = record

    def cool(self):
        self.heater.set_temp(0.)
        self.heater.smoothed_temp = 25.
        self.heater.can_extrude = False

    def unload(self):
        start = len(self.hh.gcode.executed)
        self.hh.run_gcode('MMU_UNLOAD')
        return _heater_commands(self.hh.gcode.executed[start:])

    def test_cold_cut_unloads_without_heating(self):
        self.cut_vars['cold_cut'] = True
        self.cool()
        heating = self.unload()
        self.assertEqual(self.hh.errors, [])
        self.assertEqual(heating, [])
        self.assertEqual(self.heater.target_temp, 0.)
        self.assertEqual(self.mmu.filament_pos, FILAMENT_POS_UNLOADED)
        checks = [m for m in self.moves if m[0] == CHECK_MOVE]
        self.assertEqual(checks, [(CHECK_MOVE, -self.mmu.mmu_unit().p.encoder_move_step_size, 'gear+extruder')])

    def test_cold_cut_not_freed_heats_to_unload(self):
        self.cut_vars['cold_cut'] = True
        self.cool()
        move_filament = self.mmu.move_filament

        def stuck(trace, dist, *args, **kwargs):
            actual, homed, measured, delta = move_filament(trace, dist, *args, **kwargs)
            return (actual, homed, 0., dist) if trace == CHECK_MOVE else (actual, homed, measured, delta)

        self.mmu.move_filament = stuck
        heating = self.unload()
        self.assertIn(CHECK_MOVE, [m[0] for m in self.moves])
        self.assertTrue(heating, 'expected heating after an unconfirmed cold cut')
        self.assertGreater(self.heater.target_temp, 0.)
        self.assertTrue(self.heater.can_extrude)
        self.assertEqual(self.mmu.filament_pos, FILAMENT_POS_UNLOADED)

    def test_cut_without_cold_cut_heats_first(self):
        self.cool()
        heating = self.unload()
        self.assertTrue(heating, 'a cutting macro without cold_cut still heats')
        self.assertNotIn(CHECK_MOVE, [m[0] for m in self.moves])

    def test_tip_forming_heats_even_with_cold_cut(self):
        self.mmu.has_toolhead_cutter = False # Tip forming, whatever the macro says
        self.cut_vars['cold_cut'] = True
        self.assertFalse(self.mmu.can_cut_cold())
        self.cool()
        heating = self.unload()
        self.assertTrue(heating, 'tip forming always heats')
        self.assertNotIn(CHECK_MOVE, [m[0] for m in self.moves])

    def test_hot_cut_skips_the_check(self):
        # The fake gcode_move ignores the macro's E moves, which a hot extraction off the extruder sensor
        # relies on (see test_mmu_cut_tip_after_extruder), so home off the toolhead sensor
        self.hh.run_gcode('MMU_SENSORS SENSOR=extruder ENABLE=0')
        self.cut_vars['cold_cut'] = True
        heating = self.unload()
        self.assertEqual(self.hh.errors, [])
        self.assertNotIn(CHECK_MOVE, [m[0] for m in self.moves])
        self.assertEqual(self.mmu.filament_pos, FILAMENT_POS_UNLOADED)


if __name__ == '__main__':
    unittest.main()
