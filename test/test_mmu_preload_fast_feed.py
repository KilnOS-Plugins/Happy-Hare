"""Preloading against an occupied combiner (park_at_toolhead, another gate loaded): a fresh
strand is fed most of its bowden in checked PRELOAD_FAST_STEP moves, then in short steps
until the encoder shows it has stopped."""
import logging
import unittest

from test.hh import session

logging.getLogger().setLevel(logging.CRITICAL)


class PreloadFastFeedTestCase(unittest.TestCase):
    def setUp(self):
        self.hh = session('boxturtle')
        self.hh.boot()
        self.mmu = mmu = self.hh.mmu
        self.moves = []
        self.stop_at = None         # the strand stops this far in (None: never)
        self.pos = 0.

        def move_filament(trace, dist, **kw):
            start = self.pos
            self.pos = start + dist if self.stop_at is None else min(start + dist, self.stop_at)
            self.moves.append((trace, dist))
            return dist, False, self.pos - start, 0.
        mmu.move_filament = move_filament
        mmu._preload_stall_step = lambda: 5.

    def tearDown(self):
        self.hh.close()

    def test_a_fresh_strand_is_fed_most_of_the_way_in_fast_moves(self):
        self.stop_at = 560.
        fast, moved = self.mmu._preload_fast_feed(0, 600., 70.)
        self.assertEqual((fast, moved), (380., True))
        self.assertEqual([d for t, d in self.moves], [25.] * 15 + [5.])
        self.assertTrue(all(t == "Preload fast feed" for t, d in self.moves))
        self.mmu._feed_until_stalled(0, 800. - fast, seen_moving=moved)
        steps = [d for t, d in self.moves[16:]]
        self.assertTrue(all(d == 5. for d in steps), steps)
        # Steps until the first one without movement: 560 reached, then one more
        self.assertEqual(len(steps), (560 - 380) // 5 + 1)

    def test_a_strand_further_in_stops_the_fast_feed_at_the_stop(self):
        self.stop_at = 110.         # pushed in far: the stop comes during the fast feed
        fast, moved = self.mmu._preload_fast_feed(0, 600., 70.)
        self.assertEqual((fast, moved), (125., True))
        # One fast move pushed against the stop
        self.assertEqual(len(self.moves), 5)
        self.mmu._feed_until_stalled(0, 800. - fast, seen_moving=moved)
        self.assertEqual(self.moves[-1], ("Preload feed until stall", 5.))
        self.assertEqual(len(self.moves), 6)

    def test_a_strand_that_moves_a_little_then_stops_is_at_the_stop(self):
        # Only 10mm to the stop: the next move, reading nothing, tells it from a late tip
        self.stop_at = 10.
        self.assertEqual(self.mmu._preload_fast_feed(0, 600., 70.), (50., True))

    def test_the_fast_feed_stops_short_of_a_combiner_twenty_percent_closer(self):
        bowden, margin = 600., 70.
        fast, _ = self.mmu._preload_fast_feed(0, bowden, margin)
        self.assertLess(fast, bowden / 1.2 - margin)

    def test_a_tip_short_of_the_encoder_is_not_a_stall(self):
        # The first 40mm read nothing (the tip reaches the encoder), then it moves
        readings = iter([0., 10.] + [25.] * 20)
        self.mmu.move_filament = lambda trace, dist, **kw: (self.moves.append((trace, dist)) or
                                                            (dist, False, next(readings), 0.))
        fast, moved = self.mmu._preload_fast_feed(0, 600., 70.)
        self.assertEqual((fast, moved), (380., True))

    def test_a_strand_that_never_moves_is_left_to_the_stall_feed(self):
        self.stop_at = 0.
        fast, moved = self.mmu._preload_fast_feed(0, 600., 70.)
        self.assertEqual((fast, moved), (380., False))
        # Not seen moving: no movement is not taken for the stop, and it is refused
        with self.assertRaisesRegex(Exception, "saw no movement"):
            self.mmu._feed_until_stalled(0, 50., seen_moving=moved)

    def test_a_short_bowden_gets_no_fast_feed(self):
        self.assertEqual(self.mmu._preload_fast_feed(0, 80., 70.), (0., False))
        self.assertEqual(self.moves, [])


if __name__ == '__main__':
    unittest.main()
