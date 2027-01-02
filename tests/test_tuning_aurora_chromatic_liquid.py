import unittest

import numpy as np
import pygame

from tests.render_host import RenderHost
from effects.aurora import Aurora
from effects.chromatic import Chromatic


class AuroraChromaticLiquidTuningTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((320, 240))

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def setUp(self):
        self.host = RenderHost()
        self.host.width, self.host.height = 320, 240
        self.host.initialized = True
        self.host.dt = 1 / 60
        self.host.profile = 'laptop'
        self.host.mid, self.host.treble = .4, .6
        self.surface = pygame.Surface((320, 240))
        self.waveform = np.zeros(1024)

    def test_aurora_curtains_follow_the_music_without_jitter(self):
        quiet = self.host.create(Aurora)
        loud = self.host.create(Aurora)
        history = []
        for tick in range(300):
            q = quiet._advance(0.)
            u = loud._advance(1.2 if tick % 30 < 2 else .3)
            history.append((u['u_billow'],) + u['u_amp'])
        # Bass billows the folds, every curtain follows its band, and a beat
        # sends a surge across the sky.
        self.assertGreater(u['u_billow'], q['u_billow'] + .15)
        # (mids and treble are the same for both here: curtains 1 and 2 match.)
        self.assertGreater(u['u_amp'][0], q['u_amp'][0] + .1)
        self.assertGreater(u['u_amp'][3], q['u_amp'][3] + .03)
        self.assertGreater(q['u_amp'][2], q['u_amp'][0] + .3)
        self.assertGreater(max(loud._ring.amp, u['u_ring_amp']), .05)
        self.assertEqual(q['u_ring_amp'], 0.)
        # The geometry is smoothed: no jump from one frame to the next.
        self.assertLess(np.abs(np.diff(np.array(history), axis=0)).max(), .12)
        # The hems stay green to teal; only beats push the hue a little.
        self.assertLess(abs(q['u_hue'] - Aurora.HUE_CENTRE), Aurora.HUE_SWING + 1e-9)
        self.assertLess(abs(u['u_hue'] - Aurora.HUE_CENTRE), Aurora.HUE_SWING + .12 + 1e-9)

    def test_aurora_is_bright_above_the_hems_and_dark_below(self):
        effect = self.host.create(Aurora)
        for tick in range(60):
            self.surface.fill((0, 0, 0))
            effect.draw(self.surface, self.waveform, np.zeros(512),
                        1.0 if tick % 30 == 0 else .2, tick)
        pixels = pygame.surfarray.array3d(self.surface).astype(np.float32).sum(axis=2)
        upper, floor = pixels[:, 40:130].mean(), pixels[:, 228:].mean()
        self.assertGreater(upper, 60.)
        self.assertLess(floor, upper * .25)

    def test_chromatic_rings_coexist_under_regular_beat(self):
        effect = self.host.create(Chromatic)
        fft = np.zeros(512)
        visible = []
        for tick in range(480):
            self.surface.fill((0, 0, 0))
            effect.draw(self.surface, self.waveform, fft,
                        1.0 if tick % 30 == 0 else .2, tick)
            if tick >= 120:
                visible.append(sum(
                    1 for ring in effect._rings
                    if ring[5] * max(0.0, 1.0 - (ring[2] / ring[3]) ** 3) >= 0.04))
        self.assertGreaterEqual(np.mean(visible), 2.0)
        self.assertGreaterEqual(min(visible), 1)


if __name__ == '__main__':
    unittest.main()
