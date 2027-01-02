"""Butterflies: graceful flight, guided pair dances, soft emergence."""
import math
import unittest

import numpy as np
import pygame

from tests.render_host import RenderHost
from effects.butterflies import Butterflies, WING_REACH, _delta


class ButterfliesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((320, 240))

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def setUp(self):
        self.host = RenderHost(320, 240)
        self.host.profile = 'laptop'
        self.host.mid, self.host.treble = .4, .6
        self.surface = pygame.Surface((320, 240))
        self.waveform = np.zeros(1024, dtype=np.float32)
        self.fft = np.zeros(512, dtype=np.float32)

    def draw(self, effect, beat, tick, surface=None):
        surface = surface or self.surface
        surface.fill((0, 0, 0))
        effect.draw(surface, self.waveform, self.fft, beat, tick)

    def test_population_is_bounded_and_pairs_form_and_part(self):
        effect = self.host.create(Butterflies)
        most_pairs, parted, previous = 0, 0, 0
        for tick in range(4000):
            self.draw(effect, 1.2 if tick % 26 < 2 else .2, tick)
            self.assertLessEqual(len(effect._butterflies), Butterflies.MAX_POPULATION)
            self.assertLessEqual(len(effect._pairs), Butterflies.MAX_PAIRS)
            most_pairs = max(most_pairs, len(effect._pairs))
            parted += max(0, previous - len(effect._pairs))
            previous = len(effect._pairs)
            for pair in effect._pairs:
                self.assertIs(pair.a.partner, pair.b)
                self.assertIs(pair.b.partner, pair.a)
            paired = sum(b.state == 'paired' for b in effect._butterflies)
            self.assertEqual(paired, 2 * len(effect._pairs))
        self.assertEqual(len(effect._butterflies), Butterflies.MAX_POPULATION)
        self.assertGreaterEqual(most_pairs, 2)
        self.assertGreaterEqual(parted, 2)

    def test_parted_butterflies_stay_single_for_a_while(self):
        effect = self.host.create(Butterflies)
        tick = 0
        while not effect._pairs and tick < 3000:
            self.draw(effect, .3, tick)
            tick += 1
        self.assertTrue(effect._pairs)
        pair = effect._pairs[0]
        a, b = pair.a, pair.b
        pair.part()
        effect._pairs.remove(pair)
        for later in range(200):
            self.draw(effect, .3, tick + later)
            self.assertIsNone(a.partner)
            self.assertIsNone(b.partner)

    def test_flight_and_dance_are_smooth_under_loud_alternating_audio(self):
        effect = self.host.create(Butterflies)
        worst_turn = worst_step = 0.
        for tick in range(2500):
            before = {id(b): (b.x, b.y, b.heading, b.size) for b in effect._butterflies}
            self.host.mid = self.host.treble = 6. if tick % 2 else 0.
            self.draw(effect, 6. if tick % 2 else 0., tick)
            for b in effect._butterflies:
                if id(b) in before:
                    x, y, heading, size = before[id(b)]
                    worst_turn = max(worst_turn, abs(_delta(heading, b.heading)))
                    worst_step = max(worst_step, math.hypot(b.x - x, b.y - y) / size)
                self.assertTrue(math.isfinite(b.x) and math.isfinite(b.y) and math.isfinite(b.heading))
        # No butterfly snaps round or jumps: under a fifth of a radian and a
        # sixth of its body unit per frame, free or dancing.
        self.assertLess(worst_turn, .2)
        self.assertLess(worst_step, .17)

    def test_butterflies_unfold_and_fold_away_without_popping(self):
        effect = self.host.create(Butterflies)
        effect.MAX_PAIRS = 0          # a dancer finishes its dance before it fades
        self.draw(effect, 0., 0)
        first = effect._butterflies[0]
        grows = []
        for tick in range(1, 260):
            self.draw(effect, 0., tick)
            grows.append(first.grow)
        grows = np.array(grows)
        self.assertLess(grows[Butterflies.EMERGE_AFTER - 5], .4)     # still a mote
        self.assertGreater(grows[-1], .97)
        self.assertLess(np.abs(np.diff(grows)).max(), .05)
        # End of life: it folds away gradually and is then removed.
        first.life = 0.
        sizes = []
        for tick in range(260, 500):
            self.draw(effect, 0., tick)
            if first not in effect._butterflies:
                break
            sizes.append(first.grow)
        self.assertNotIn(first, effect._butterflies)
        self.assertGreater(len(sizes), 40)
        self.assertLess(np.abs(np.diff(sizes)).max(), .05)

    def test_everything_stays_inside_the_frame_on_wide_and_tall_screens(self):
        for size in ((320, 240), (240, 320), (400, 140)):
            effect = self.host.create(Butterflies)
            surface = pygame.Surface(size)
            for tick in range(1500):
                self.draw(effect, 6. if tick % 40 < 20 else 0., tick, surface)
                for b in effect._butterflies:
                    pad = b.size * WING_REACH
                    self.assertGreaterEqual(b.x, pad, size)
                    self.assertLessEqual(b.x, size[0] - pad, size)
                    self.assertGreaterEqual(b.y, pad, size)
                    self.assertLessEqual(b.y, size[1] - pad, size)
            lit = pygame.surfarray.array3d(surface).max(axis=2) > 12
            self.assertGreater(lit.sum(), 200, size)
            self.assertFalse(lit[0].any() or lit[-1].any() or lit[:, 0].any() or lit[:, -1].any(), size)

    def test_free_butterflies_turn_back_before_the_edge_instead_of_sticking_to_it(self):
        effect = self.host.create(Butterflies)
        effect.MAX_PAIRS = 0                      # free flight only
        at_wall = frames = 0
        for tick in range(3000):
            self.draw(effect, .5, tick)
            for b in effect._butterflies:
                if b.state == 'free' and b.grow > .9:
                    frames += 1
                    pad = b.size * (WING_REACH + .15) + .5
                    at_wall += (b.x <= pad or b.x >= 320 - pad or b.y <= pad or b.y >= 240 - pad)
        self.assertGreater(frames, 5000)
        self.assertLess(at_wall / frames, .02)

    def test_resize_keeps_butterflies_and_scales_them(self):
        effect = self.host.create(Butterflies)
        for tick in range(400):
            self.draw(effect, .5, tick)
        before = [(b.x / 320, b.y / 240, b.size) for b in effect._butterflies]
        count, pairs = len(effect._butterflies), len(effect._pairs)
        big = pygame.Surface((640, 480))
        effect._resize((640, 480))
        self.assertEqual((len(effect._butterflies), len(effect._pairs)), (count, pairs))
        for (x, y, size), b in zip(before, effect._butterflies):
            self.assertAlmostEqual(b.x / 640, x)
            self.assertAlmostEqual(b.y / 480, y)
            self.assertAlmostEqual(b.size, size * 2)
        self.draw(effect, .5, 400, big)
        effect.release()
        effect.release()
        self.assertEqual(effect._butterflies, [])


if __name__ == "__main__":
    unittest.main()
