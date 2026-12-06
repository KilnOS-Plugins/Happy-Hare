"""MmuEncoderStallEndstop: a software endstop that ends a feed once the (host-read, analog)
encoder stops following the gear."""
import logging
import unittest

from test.hh import session

logging.getLogger().setLevel(logging.CRITICAL)


class Feed:
    """A gear feeding at 'speed' mm/s from t=0; the strand stops at 'stop_at' mm (None: never)
    and the encoder sees it only from 'reach' mm on. Samples every 20ms, in batches of 8."""

    def __init__(self, speed=15., stop_at=None, reach=0., resolution=5.26, scale=1.):
        self.speed, self.stop_at, self.reach = speed, stop_at, reach
        self.resolution, self.scale = resolution, scale
        self.listeners = []
        self.position = 0.
        self.interpolate = True
        self.count = 0

    # MCU_stepper
    def get_past_mcu_position(self, t):
        return max(t, 0.) * self.speed * 1000.

    def mcu_to_commanded_position(self, mcu_pos):
        return mcu_pos / 1000.

    # Counter
    def add_sample_listener(self, fn):
        self.listeners.append(fn)

    def remove_sample_listener(self, fn):
        self.listeners.remove(fn)

    def strand(self, t):
        g = max(t, 0.) * self.speed
        if self.stop_at is not None:
            g = min(g, self.stop_at)
        return max(g - self.reach, 0.) * self.scale

    def run(self, endstop, until, batch=8, dt=0.02):
        t = 0.
        while t < until and endstop._completion is not None:
            samples = []
            for _ in range(batch):
                t += dt
                samples.append((t, 0.6))
            self.position = self.strand(t) / self.resolution
            for fn in list(self.listeners):
                fn(samples)
        return t


class EncoderStallEndstopTestCase(unittest.TestCase):
    def setUp(self):
        self.hh = session('boxturtle')
        self.hh.boot()
        from extras.mmu.unit.mmu_encoder import MmuEncoderStallEndstop
        self.cls = MmuEncoderStallEndstop

    def tearDown(self):
        self.hh.close()

    def endstop(self, feed, still_limit=None):
        enc = type('E', (), {})()
        enc.printer, enc.name, enc.counter = self.hh.printer, 'enc', feed
        enc.get_resolution = lambda: feed.resolution
        es = self.cls(enc)
        es.add_stepper(feed)
        es.still_limit = still_limit
        es.home_start(0., 0., 0, 0.)
        return es

    def test_a_strand_that_stops_triggers_within_a_few_mm(self):
        feed = Feed(stop_at=300.)
        es = self.endstop(feed)
        t = feed.run(es, 60.)
        self.assertEqual(es.reason, 'stall')
        trig = es.home_wait(t)
        # Triggered at the window's start: at most a window before the stop...
        self.assertGreaterEqual(trig * feed.speed, 300. - es.WINDOW - 1.)
        # ...and the gear ran on past the stop by under the window plus a batch's latency
        self.assertLess(t * feed.speed - 300., es.WINDOW + 0.2 * feed.speed)

    def test_a_moving_strand_never_triggers(self):
        feed = Feed()
        es = self.endstop(feed)
        feed.run(es, 30.)
        self.assertIsNone(es.reason)
        with self.assertRaisesRegex(Exception, "No trigger"):
            es.home_wait(30.)

    def test_an_encoder_reading_8_percent_low_still_counts_as_following(self):
        feed = Feed(scale=0.92)
        es = self.endstop(feed)
        feed.run(es, 30.)
        self.assertIsNone(es.reason)

    def test_a_tip_short_of_the_encoder_is_not_a_stall(self):
        feed = Feed(reach=40., stop_at=200.)
        es = self.endstop(feed)
        feed.run(es, 60.)
        self.assertEqual(es.reason, 'stall')
        self.assertGreater(es.home_wait(0.) * feed.speed, 150.)

    def test_no_movement_at_all_is_still_after_the_limit(self):
        feed = Feed(stop_at=0.)
        es = self.endstop(feed, still_limit=50.)
        t = feed.run(es, 60.)
        self.assertEqual(es.reason, 'still')
        self.assertLess(t * feed.speed, 50. + 0.2 * feed.speed)

    def test_no_movement_without_a_limit_runs_the_full_move(self):
        feed = Feed(stop_at=0.)
        es = self.endstop(feed)
        feed.run(es, 10.)
        self.assertIsNone(es.reason)

    def test_the_listener_is_removed_after_the_move(self):
        feed = Feed(stop_at=100.)
        es = self.endstop(feed)
        t = feed.run(es, 60.)
        es.home_wait(t)
        self.assertEqual(feed.listeners, [])



class IfsArrangementTestCase(unittest.TestCase):
    """An analog wheel per gate (the AD5X IFS): each has its stall endstop on the gear, and a
    preload against a stop feeds in one move on it."""

    def setUp(self):
        from test.test_mmu_per_gate_encoder import per_gate_session, ANALOG_PINS
        self.hh = per_gate_session(pin_key='analog_pin', pins=ANALOG_PINS)
        self.addCleanup(self.hh.close)
        self.mmu = self.hh.mmu
        self.moves = []

    def test_each_gate_has_its_encoders_stall_endstop(self):
        for g in range(4):
            stall = self.mmu._encoder_stall_endstop(g)
            enc = self.mmu.mmu_unit(0).encoder_for(g)
            self.assertIs(stall, enc.stall_endstop)
            self.assertTrue(self.mmu.drive(g).has_endstop(stall.name))
            self.assertTrue(stall.get_steppers())

    def feed(self, outcomes, at_stop_ok=False, further_limit=None):
        """outcomes: per homing move, (distance, reason or None)"""
        stall = self.mmu._encoder_stall_endstop(1)
        seq = list(outcomes)
        def move_filament(trace, dist, homing_move=0, endstop_name=None, **kw):
            self.assertEqual(homing_move, 1)
            self.assertEqual(endstop_name, stall.name)
            actual, reason = seq.pop(0)
            self.moves.append((dist, stall.still_limit))
            stall.reason = reason
            return min(actual, dist), reason is not None, actual, 0.
        self.mmu.move_filament = move_filament
        return self.mmu._feed_until_stopped(1, stall, 800., at_stop_ok=at_stop_ok,
                                            further_limit=further_limit)

    def test_a_stop_ends_it_in_one_move(self):
        self.assertEqual(self.feed([(612., 'stall')]), 612.)
        self.assertEqual(self.moves, [(800., self.mmu.PRELOAD_STILL_LIMIT)])

    def test_a_fresh_strand_that_never_moves_is_an_error(self):
        with self.assertRaisesRegex(Exception, "Gate 1: the encoder saw no movement after feeding 50.0mm"):
            self.feed([(50., 'still')])

    def test_a_parked_strand_already_at_the_stop_is_parked(self):
        self.assertEqual(self.feed([(10., 'still')], at_stop_ok=True), 10.)
        self.assertEqual(self.moves[0][1], self.mmu.PRELOAD_START_STEPS * self.mmu._preload_stall_step())

    def test_still_moving_at_the_limit_feeds_on(self):
        self.assertEqual(self.feed([(800., None), (150., 'stall')], further_limit=1000.), 950.)
        self.assertEqual(self.moves[1], (200., None))

    def test_no_stop_at_all_is_an_error(self):
        with self.assertRaisesRegex(Exception, "did not stop at the toolhead within 800.0mm"):
            self.feed([(800., None)])


if __name__ == '__main__':
    unittest.main()
