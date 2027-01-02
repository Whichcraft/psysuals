"""Cube 2, Lissajous 2, independent TriFlux spins and irregular Ferrofluid spikes."""
import math
import unittest
from unittest import mock

import numpy as np
import pygame

from tests.render_host import RenderHost
from effects import ferrofluid
from effects.cube2 import Cube2
from effects.ferrofluid import Ferrofluid
from effects.lissajous import Lissajous
from effects.lissajous2 import Lissajous2
from effects.triflux import Attractor


class Cube2Lissajous2TriFluxTests(unittest.TestCase):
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

    @staticmethod
    def lit_box(surface):
        """Bounding box (left, top, right, bottom) of the non-black pixels."""
        lit = pygame.surfarray.array3d(surface).max(axis=2) > 12
        xs, ys = np.nonzero(lit.any(axis=1))[0], np.nonzero(lit.any(axis=0))[0]
        return int(xs[0]), int(ys[0]), int(xs[-1]) + 1, int(ys[-1]) + 1

    # ── Cube 2 ───────────────────────────────────────────────────────────────

    def test_cube2_motion_has_no_jumps_under_loud_alternating_audio(self):
        effect = self.host.create(Cube2)
        steps, scales = [], []
        for tick in range(240):
            previous = np.array([effect.rx, effect.ry, effect.rz])
            self.host.mid = self.host.treble = 6. if tick % 2 else 0.
            self.draw(effect, 6. if tick % 2 else 0., tick)
            steps.append(np.array([effect.rx, effect.ry, effect.rz]) - previous)
            scales.append(effect.scale)
        steps, scales = np.array(steps), np.array(scales)
        # The turn per frame is bounded and changes by a tiny amount per frame.
        self.assertLess(np.abs(steps[:, :3]).max(), max(Cube2.SPIN) * Cube2.SPEED_MAX * 1.5)
        self.assertLess(np.abs(np.diff(steps, axis=0)).max(), .0012)
        self.assertLessEqual(scales.max(), Cube2.SCALE_MAX + 1e-9)
        self.assertLess(np.abs(np.diff(scales)).max(), .03)

    def test_cube2_swells_on_a_beat_without_bouncing_and_settles(self):
        effect = self.host.create(Cube2)
        self.host.mid = self.host.treble = 0.
        for tick in range(60):
            self.draw(effect, 0., tick)
        rest = effect.scale
        self.assertAlmostEqual(rest, 1., delta=.005)
        history, beat = [], 1.2
        for tick in range(60, 300):
            self.draw(effect, beat, tick)
            beat *= .9
            history.append(effect.scale)
        history = np.array(history)
        self.assertGreater(history.max() - rest, .06)
        # One rise and one fall: the size never dips below rest (no spring).
        peak = int(history.argmax())
        self.assertTrue((np.diff(history[:peak + 1]) >= -1e-9).all())
        self.assertTrue((np.diff(history[peak:]) <= 1e-9).all())
        self.assertGreaterEqual(history.min(), rest - 1e-6)
        self.assertAlmostEqual(history[-1], rest, delta=.01)

    def test_cube2_draws_inside_the_frame_on_wide_and_tall_screens(self):
        for size in ((320, 240), (240, 320), (400, 120)):
            effect = self.host.create(Cube2)
            surface = pygame.Surface(size)
            for tick in range(90):
                self.draw(effect, 1.2 if tick % 20 == 0 else .2, tick, surface)
                left, top, right, bottom = self.lit_box(surface)
                pad = 2
                self.assertGreaterEqual(left, pad, size)
                self.assertGreaterEqual(top, pad, size)
                self.assertLessEqual(right, size[0] - pad, size)
                self.assertLessEqual(bottom, size[1] - pad, size)
            # It fills a good part of the shorter side.
            self.assertGreater(min(right - left, bottom - top), min(size) * .4, size)
            self.assertEqual(len(effect._bodies()), 2)      # no satellites

    def test_cube2_both_cubes_leave_trailing_lines(self):
        # The composer fades the frame by TRAIL_ALPHA; a slow fade keeps the
        # edges of the last moments visible.
        self.assertGreater(Cube2.TRAIL_ALPHA, 0)
        self.assertLessEqual(Cube2.TRAIL_ALPHA, 30)
        effect = self.host.create(Cube2)
        fade = pygame.Surface((320, 240), pygame.SRCALPHA)
        fade.fill((0, 0, 0, Cube2.TRAIL_ALPHA))
        single = pygame.Surface((320, 240))
        self.surface.fill((0, 0, 0))
        for tick in range(120):
            self.surface.blit(fade, (0, 0))
            effect.draw(self.surface, self.waveform, self.fft, .8, tick)
        single.fill((0, 0, 0))
        effect._beat_prev = 10.        # no reversal and no motion to speak of
        before = (effect.rx, effect.ry, effect.rz)
        effect.draw(single, self.waveform, self.fft, .8, 120)
        lit = lambda surface: pygame.surfarray.array3d(surface).max(axis=2) > 12
        trail = lit(self.surface) & ~lit(single)
        # Trails lie around the outer cube and around the inner one.
        self.assertGreater(trail.sum(), lit(single).sum() * .5)
        centre = trail[160 - 24:160 + 24, 120 - 24:120 + 24]
        self.assertGreater(centre.sum(), 20)

    def test_cube2_strong_beats_reverse_the_tumble_smoothly(self):
        effect = self.host.create(Cube2)
        turns, flips, previous = [], 0, effect.direction
        for tick in range(6000):
            self.draw(effect, 1.2 if tick % 40 < 2 else .1, tick)
            turns.append(effect.turn)
            if effect.direction != previous:
                flips += 1
                previous = effect.direction
        turns = np.array(turns)
        self.assertGreaterEqual(flips, 3)
        # At most one reversal per hold time, and it eases through zero.
        self.assertLessEqual(flips, 6000 / Cube2.FLIP_HOLD)
        self.assertLess(turns.min(), -.9)
        self.assertGreater(turns.max(), .9)
        self.assertLess(np.abs(np.diff(turns)).max(), 2 * Cube2.TURN_RATE + 1e-9)
        # Weak beats never reverse it.
        calm = self.host.create(Cube2)
        for tick in range(1200):
            self.draw(calm, .3 if tick % 40 < 2 else .1, tick)
        self.assertEqual(calm.direction, 1.)
        self.assertAlmostEqual(calm.turn, 1.)

    def test_cube2_stays_one_rigid_cube(self):
        effect = self.host.create(Cube2)
        edges = Cube2.EDGES
        for tick in range(300):
            self.host.mid = self.host.treble = 6. if tick % 2 else 0.
            self.draw(effect, 6. if tick % 7 == 0 else 0., tick)
            outer, inner = (body[0] for body in effect._bodies())
            # All twelve edges have one length and meet at right angles.
            lengths = np.linalg.norm(outer[edges[:, 0]] - outer[edges[:, 1]], axis=1)
            np.testing.assert_allclose(lengths, 2. * effect.scale, rtol=1e-9)
            a, b, c = outer[1] - outer[0], outer[3] - outer[0], outer[4] - outer[0]
            self.assertAlmostEqual(float(a @ b), 0., places=9)
            self.assertAlmostEqual(float(a @ c), 0., places=9)
            self.assertAlmostEqual(float(b @ c), 0., places=9)
            # The inner cube never moves against the outer one.
            np.testing.assert_allclose(inner, outer * Cube2.INNER, rtol=0, atol=1e-12)
            # Weak perspective: the nearest corner is drawn at most a fifth
            # larger than the farthest one, so the cube keeps its shape.
            depth = outer[:, 2] + Cube2.CAMERA
            self.assertLess(depth.max() / depth.min(), 1.2)
            # It fits a landscape frame as it is: the fit never rescales it.
            points, _ = effect._project(outer, (320, 240))
            np.testing.assert_allclose(effect._fit_viewport(points, 320, 240), points)

    # ── Lissajous 2 ──────────────────────────────────────────────────────────

    def _lit(self, surface):
        return pygame.surfarray.array3d(surface).max(axis=2) > 12

    def test_lissajous2_has_the_same_pattern_and_motion_as_lissajous(self):
        first, second = self.host.create(Lissajous), self.host.create(Lissajous2)
        for tick in range(400):
            self.host.mid = .3 + .3 * math.sin(tick * .05)
            beat = 1.2 if tick % 26 < 2 else .2
            self.draw(first, beat, tick)
            self.draw(second, beat, tick)
        np.testing.assert_allclose(np.array(second.hist), np.array(first.hist))
        for name in ("t", "rx", "ry", "scale", "hue", "dx", "dz"):
            self.assertAlmostEqual(getattr(second, name), getattr(first, name), places=12, msg=name)
        self.assertEqual((Lissajous2.TRAIL, Lissajous2.N_SYM), (Lissajous.TRAIL, Lissajous.N_SYM))
        # The vertices drawn are points of that same trail, head included.
        x, y, depth, age = second._trail((320, 240))
        self.assertEqual(age[-1], 1.)
        self.assertGreaterEqual(len(x), len(second.hist) // Lissajous2.STRIDE)

    def test_lissajous2_is_a_little_larger_and_never_leaves_the_screen(self):
        # Quiet: about 15 % larger than Lissajous (focal length 0.52).
        self.assertAlmostEqual(Lissajous2.view_scale(1.), Lissajous2.FOV)
        self.assertGreater(Lissajous2.FOV, .52 * 1.1)
        for size in ((320, 240), (240, 320), (400, 120)):
            effect = self.host.create(Lissajous2)
            surface = pygame.Surface(size)
            worst = swell = 0.
            for tick in range(900):
                loud = tick % 300 < 200
                self.host.mid = self.host.treble = 6. if loud else 0.
                self.draw(effect, 6. if loud else 0., tick, surface)
                x, y, _, _ = effect._trail(size)
                worst = max(worst, float(np.hypot(x, y).max()) / (min(size) / 2))
                swell = max(swell, float(effect.scale))
            self.assertGreater(swell, 1.21)                 # far enough for the bound to act
            self.assertLess(worst, Lissajous2.REACH_MAX)
            lit = pygame.surfarray.array3d(surface).max(axis=2) > 12
            self.assertFalse(lit[0].any() or lit[-1].any() or lit[:, 0].any() or lit[:, -1].any(), size)
        self.host.mid, self.host.treble = .4, .6
        # The bound holds for every size the knot can take.
        for scale in np.linspace(.5, 1.6, 23):
            radius = math.sqrt(3.) * scale
            reach = radius / math.sqrt(Lissajous2.CAMERA ** 2 - radius ** 2) * Lissajous2.view_scale(scale)
            self.assertLessEqual(reach, Lissajous2.REACH_MAX / 2 + 1e-9)

    def test_lissajous2_lines_cover_far_less_of_the_frame(self):
        first, second = self.host.create(Lissajous), self.host.create(Lissajous2)
        one, two = pygame.Surface((640, 480)), pygame.Surface((640, 480))
        for tick in range(700):
            beat = 1.2 if tick % 26 < 2 else .2
            self.draw(first, beat, tick, one)
            self.draw(second, beat, tick, two)
        wide, clean = self._lit(one), self._lit(two)
        self.assertGreater(clean.mean(), .02)
        self.assertLess(clean.mean(), wide.mean() * .6)
        # The three head points are still there (further out: it is larger).
        white = lambda surface: pygame.surfarray.array3d(surface).min(axis=2) > 250
        self.assertGreater(white(one).sum(), 6)
        self.assertGreater(white(two).sum(), 6)

    def test_lissajous2_near_lines_cut_cleanly_through_far_lines(self):
        effect = self.host.create(Lissajous2)
        self.host.treble = 0.
        surface = pygame.Surface((640, 480))
        for tick in range(500):
            self.draw(effect, .2, tick, surface)
        x, y, depth, age = effect._trail((640, 480))
        points = np.column_stack((320 + x, 240 + y))
        n = len(points)
        found = clean = 0
        for i in range(n - 1):
            gap = np.hypot(*(points - points[i]).T)
            apart = np.abs(np.arange(n) - i) > n // 10
            for j in np.nonzero(apart & (gap < 2.) & (depth - depth[i] > .5))[0][:1]:
                # i is nearer to the camera than j. Just beside the near line
                # the black gap must interrupt the far line.
                direction = points[i + 1] - points[i]
                normal = np.array([-direction[1], direction[0]]) / (np.hypot(*direction) + 1e-9)
                thick = max(1., 480 / 420.) * (.8 + 2.4 * age[i])
                for side in (-1., 1.):
                    px, py = (points[i] + normal * side * (thick / 2 + 1.6)).round().astype(int)
                    if 0 <= px < 640 and 0 <= py < 480:
                        found += 1
                        clean += sum(surface.get_at((int(px), int(py)))[:3]) < 90
        self.assertGreater(found, 6)
        # Another strand may pass close by now and then; nearly all are clean.
        self.assertGreater(clean, found * .8)

    def test_lissajous2_trail_duration_is_independent_of_fps(self):
        lengths = []
        for fps in (30, 60, 120):
            self.host.dt = 1 / fps
            effect = self.host.create(Lissajous2)
            for tick in range(fps * 2):
                self.draw(effect, .2, tick)
            lengths.append(len(effect.hist))
        self.host.dt = 1 / 60
        self.assertLessEqual(max(lengths) - min(lengths), 1)

    # ── TriFlux ──────────────────────────────────────────────────────────────

    def _three_large_triangles(self):
        effect = self.host.create(Attractor)
        effect._auto_cd = 10 ** 9
        self.draw(effect, 0., 0)
        for _ in range(Attractor.N_ACTIVE_MAX):
            effect._activate(0.)
        tiles = [effect.tiles[i] for i in effect.active_ids]
        self.assertEqual(len(tiles), Attractor.N_ACTIVE_MAX)
        for tile in tiles:
            tile["life"] = 10 ** 6
        return effect, tiles

    def test_triflux_large_triangles_turn_at_their_own_speeds(self):
        effect, tiles = self._three_large_triangles()
        shares = sorted(tile["spin_share"] for tile in tiles)
        self.assertGreater(min(np.diff(shares)), .25)
        self.assertGreaterEqual(shares[0], Attractor.SPIN_SHARE[0])
        self.assertLessEqual(shares[-1], Attractor.SPIN_SHARE[1])
        for tick in range(1, 400):
            self.draw(effect, .5, tick)       # steady level: no beat rise, no reversal
        speeds = sorted(abs(tile["rot_vel"]) for tile in tiles)
        self.assertGreater(speeds[1], speeds[0] * 1.1)
        self.assertGreater(speeds[2], speeds[1] * 1.1)
        # Each one settled at its own share of the common speed.
        ratios = [abs(tile["rot_vel"]) / tile["spin_share"] for tile in tiles]
        self.assertLess(np.ptp(ratios), .15 * np.mean(ratios))
        self.assertLessEqual(speeds[2], Attractor.SPIN_MAX + 1e-9)

    def test_triflux_strong_beats_reverse_large_triangles_smoothly(self):
        effect, tiles = self._three_large_triangles()
        start = [tile["spin_dir"] for tile in tiles]
        flips = [0] * len(tiles)
        previous = list(start)
        jumps = []
        for tick in range(1, 1500):
            before = [tile["rot_vel"] for tile in tiles]
            self.draw(effect, 1.2 if tick % 40 < 2 else .1, tick)
            for index, tile in enumerate(tiles):
                tile["life"] = 10 ** 6
                if tile["spin_dir"] != previous[index]:
                    flips[index] += 1
                    previous[index] = tile["spin_dir"]
                jumps.append(abs(tile["rot_vel"] - before[index]))
        # Every triangle turned around at least once, not all in the same frames.
        self.assertTrue(all(count >= 1 for count in flips), flips)
        self.assertGreater(len(set(flips)), 1, flips)
        # The speed eases through zero; it never jumps to the other sign.
        self.assertLess(max(jumps), Attractor.SPIN_KICK * 1.5 * Attractor.SPIN_SHARE[1] + .01)
        for tile in tiles:
            self.assertLessEqual(abs(tile["rot_vel"]), Attractor.SPIN_MAX + 1e-9)

    def test_triflux_weak_beats_do_not_reverse(self):
        effect, tiles = self._three_large_triangles()
        start = [tile["spin_dir"] for tile in tiles]
        for tick in range(1, 600):
            self.draw(effect, .3 if tick % 40 < 2 else .1, tick)
            for tile in tiles:
                tile["life"] = 10 ** 6
        self.assertEqual([tile["spin_dir"] for tile in tiles], start)

    # ── Ferrofluid ───────────────────────────────────────────────────────────

    def _row_alignment(self):
        """How well the spikes keep to the rows of the lattice: 1 = perfectly."""
        effect = self.host.create(Ferrofluid)
        effect._poles[:] = 0.          # one round droplet in the middle
        self.host.mid = self.host.treble = 0.
        self.draw(effect, 0., 0)
        field = effect._field
        inner = field[1:-1, 1:-1]
        peak = np.ones_like(inner, dtype=bool)
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                if dx or dy:
                    peak &= inner > field[1 + dy:field.shape[0] - 1 + dy, 1 + dx:field.shape[1] - 1 + dx]
        x, y = effect._x[1:-1, 1:-1][peak], effect._y[1:-1, 1:-1][peak]
        keep = np.hypot(x, y) < .75
        x, y = x[keep], y[keep]
        self.assertGreaterEqual(len(x), 8)
        ca, sa = math.cos(effect._time * .12), math.sin(effect._time * .12)
        qx, qy = ca * x - sa * y, sa * x + ca * y
        phase = 20. * (.5 * qx + .8660254 * qy)
        return float(np.hypot(np.cos(phase).mean(), np.sin(phase).mean()))

    def test_ferrofluid_spikes_do_not_stand_in_straight_rows(self):
        with mock.patch.object(ferrofluid, "_WARP", 0.), mock.patch.object(ferrofluid, "_JITTER", 0.):
            regular = self._row_alignment()
        irregular = self._row_alignment()
        self.assertGreater(regular, .9)      # the undisturbed lattice: straight rows
        self.assertLess(irregular, .6)
        self.assertGreater(ferrofluid._JITTER, 1.)
        # The offset keeps every spike inside its own cell.
        self.assertLess(ferrofluid._JITTER / 2 + .35 + 1., math.pi)


if __name__ == "__main__":
    unittest.main()
