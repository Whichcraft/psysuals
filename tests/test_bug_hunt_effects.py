"""Regression tests for the 2027-01-02 bug hunt through all effects."""
import unittest

import numpy as np
import pygame

import math

from effects import ferrofluid as ferrofluid_module
from effects.aurora import Aurora
from effects.chromaweave import ChromaWeave
from effects.ferrofluid import Ferrofluid
from effects.fireworks import Fireworks
from effects.flowfield import FlowField
from effects import lanterns as lanterns_module
from effects.hexloom import HexLoom
from effects.lanterns import Lanterns
from effects.lattice import Lattice
from effects.mobius import Mobius
from effects.lotusbloom import LotusBloom
from effects.mandalaloom import MandalaLoom
from effects.moireweave import MoireWeave
from effects.novaweave import NovaWeave
from effects.persistence import Persistence
from effects.phason import Phason
from effects.plasma_gl import PlasmaGL
from effects.prismtide import PrismTide
from effects.spectrum import Bars
from effects.spiralweave import SpiralWeave
from effects.triflux import Attractor as TriFlux
from effects.utils import CLOCK_WRAP
from tests.render_host import RenderHost


class EffectBugHuntTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((64, 64))

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def setUp(self):
        self.host = RenderHost(160, 120)
        self.surface = pygame.Surface((160, 120))
        rng = np.random.default_rng(3)
        self.waveform = rng.uniform(-0.5, 0.5, 1024).astype(np.float32)
        self.fft = rng.uniform(0.0, 1.0, 512).astype(np.float32)

    def test_fireworks_samples_both_axes_of_an_external_motion_field(self):
        # The vertical cache used to stay uninitialised memory, which could
        # hold NaN and crash the trail advection with an index error.
        fireworks = self.host.create(Fireworks)
        fireworks.draw(self.surface, self.waveform, self.fft, 0.0, 0)
        shape = (40, 60)
        vx = np.full(shape, 2.0, dtype=np.float32)
        vy = np.full(shape, -3.0, dtype=np.float32)
        fireworks.set_motion_field((vx, vy))
        fireworks._external_cache_vx.fill(np.nan)
        fireworks._external_cache_vy.fill(np.nan)
        fireworks.draw(self.surface, self.waveform, self.fft, 0.5, 1)
        np.testing.assert_allclose(fireworks._external_cache_vx, 2.0 * 0.18, rtol=1e-6)
        np.testing.assert_allclose(fireworks._external_cache_vy, -3.0 * 0.18, rtol=1e-6)

    def test_fireworks_follows_a_live_ferrofluid_field(self):
        producer = self.host.create(Ferrofluid)
        fireworks = self.host.create(Fireworks)
        for tick, beat in enumerate((0.0, 3.0, 6.0) * 8):
            producer.draw(self.surface, self.waveform, self.fft, beat, tick)
            fireworks.set_motion_field(producer.get_motion_field())
            fireworks.draw(self.surface, self.waveform, self.fft, beat, tick)
            self.assertTrue(np.isfinite(fireworks._external_cache_vy).all())

    def test_persistence_keeps_what_is_under_it(self):
        # The composer draws the trail fade and the background first; an
        # opaque final blit used to wipe both.
        for size in ((160, 120), (320, 240)):
            host = RenderHost(*size)
            effect = host.create(Persistence)
            surface = pygame.Surface(size)
            surface.fill((0, 90, 0))
            effect.draw(surface, self.waveform, self.fft, 0.4, 0)
            pixels = pygame.surfarray.array3d(surface)
            self.assertTrue((pixels[..., 1] >= 90).all(), size)
            self.assertGreater(int((pixels[..., 0] > 40).sum()), 50, size)

    def test_triflux_tile_count_does_not_explode_on_tall_frames(self):
        counts = {}
        for size in ((320, 180), (180, 320), (24, 400)):
            host = RenderHost(*size)
            effect = host.create(TriFlux)
            effect.draw(pygame.Surface(size), self.waveform, self.fft, 0.4, 0)
            counts[size] = len(effect.tiles)
            self.assertTrue(effect._interior_indices() or size[0] < 100, size)
        self.assertLessEqual(counts[(180, 320)], counts[(320, 180)] * 1.3)
        self.assertLessEqual(counts[(24, 400)], counts[(320, 180)])

    # -- long uptime ---------------------------------------------------------

    def _frame_change(self, effect, host, frames=60):
        surface = pygame.Surface((host.width, host.height))
        silent = np.zeros(512, dtype=np.float32)
        previous, changes = None, []
        for tick in range(frames):
            host.mid = .75 + .75 * math.sin(tick / 15)
            surface.fill((0, 0, 0))
            effect.draw(surface, self.waveform, silent, 0.0, tick)
            pixels = pygame.surfarray.array3d(surface).astype(np.int16)
            if previous is not None:
                changes.append(float(np.abs(pixels - previous).mean()))
            previous = pixels
        return float(np.mean(changes))

    def test_mandalaloom_stays_as_calm_after_long_uptime(self):
        # The twist used to be multiplied by the distance travelled, so after
        # some minutes every change of the mids scrambled the whole weave.
        changes = []
        for travel in (0.0, 600.0, 9990.0):
            host = RenderHost(160, 90)
            effect = host.create(MandalaLoom)
            effect._travel = travel
            changes.append(self._frame_change(effect, host))
        self.assertLess(changes[1], changes[0] * 1.5)
        self.assertLess(changes[2], changes[0] * 1.5)

    def test_field_clocks_stay_small_and_wrap_without_a_jump(self):
        y, x = np.mgrid[-1:1:54j, -1.78:1.78:96j].astype(np.float32)
        cases = ((NovaWeave, "u_time", CLOCK_WRAP), (SpiralWeave, "u_time", CLOCK_WRAP),
                 (ChromaWeave, "u_time", CLOCK_WRAP), (MandalaLoom, "u_time", CLOCK_WRAP),
                 (MandalaLoom, "u_travel", MandalaLoom.TRAVEL_WRAP),
                 (PrismTide, "u_time", CLOCK_WRAP), (HexLoom, "u_time", CLOCK_WRAP),
                 (MoireWeave, "u_time", CLOCK_WRAP), (LotusBloom, "u_time", CLOCK_WRAP),
                 (Aurora, "u_shimmer", CLOCK_WRAP), (Aurora, "u_time", CLOCK_WRAP * 100.))
        for cls, name, wrap in cases:
            host = RenderHost(96, 54)
            host.mid = host.treble = 0.6
            effect = host.create(cls)
            uniforms = effect._advance(0.5)
            for key, value in uniforms.items():
                if isinstance(value, float):
                    self.assertLess(abs(value), 70000.0, (cls.__name__, key))
            start = 0.37
            first = cls.CPU_FIELD(x, y, dict(uniforms, **{name: start})).astype(np.int16)
            again = cls.CPU_FIELD(x, y, dict(uniforms, **{name: start + wrap})).astype(np.int16)
            moved = cls.CPU_FIELD(x, y, dict(uniforms, **{name: start + wrap * .37})).astype(np.int16)
            seam = float(np.abs(first - again).mean())
            self.assertLess(seam, 1.5, (cls.__name__, name))
            # The clock must matter at all, or the check above proves nothing.
            self.assertGreater(float(np.abs(first - moved).mean()), max(seam * 3, 0.03), (cls.__name__, name))
            # A day of uptime keeps every clock within its wrap.
            attribute = {"u_time": "_time", "u_travel": "_travel", "u_shimmer": "_shimmer"}[name]
            setattr(effect, attribute, 86400.0)
            effect._advance(0.5)
            self.assertLess(getattr(effect, attribute), wrap, (cls.__name__, name))

    def _frozen_frame(self, effect, size, **state):
        for name, value in state.items():
            setattr(effect, name, value)
        surface = pygame.Surface(size)
        effect.draw(surface, self.waveform, self.fft, 0.4, 5)
        return pygame.surfarray.array3d(surface).astype(np.int16)

    def test_shader_effect_clocks_wrap_without_a_jump(self):
        size = (96, 54)
        cases = ((Phason, "_advance_state", "_time", CLOCK_WRAP * 10.),
                 (Ferrofluid, "_advance_state", "_time", CLOCK_WRAP),
                 (Ferrofluid, "_advance_state", "_spike_time", ferrofluid_module._SPIKE_WRAP),
                 (PlasmaGL, "_advance", "_time", CLOCK_WRAP))
        for cls, advance, attribute, wrap in cases:
            host = RenderHost(*size)
            effect = host.create(cls)
            surface = pygame.Surface(size)
            for tick in range(3):
                effect.draw(surface, self.waveform, self.fft, 0.4, tick)
            # A day of uptime keeps the clock within its wrap.
            setattr(effect, attribute, 86400.0)
            effect.draw(surface, self.waveform, self.fft, 0.4, 4)
            self.assertLess(getattr(effect, attribute), wrap, (cls.__name__, attribute))
            # Freeze the clocks and compare one period apart.
            setattr(effect, advance, lambda *args: (0.3, 0.4, 0.2))
            start = 1.37
            first = self._frozen_frame(effect, size, **{attribute: start})
            again = self._frozen_frame(effect, size, **{attribute: start + wrap})
            moved = self._frozen_frame(effect, size, **{attribute: start + wrap * .37})
            seam = float(np.abs(first - again).mean())
            self.assertLess(seam, 1.5, (cls.__name__, attribute))
            self.assertGreater(float(np.abs(first - moved).mean()), max(seam * 3, 0.03), (cls.__name__, attribute))

    def test_lanterns_reuse_their_glow_sprites(self):
        # Exact size and colour keys missed the cache on nearly every call.
        size = (640, 360)
        host = RenderHost(*size)
        effect = host.create(Lanterns)
        surface = pygame.Surface(size)
        built = []
        for tick in range(150):
            host.mid = .5 + .4 * math.sin(tick / 20)
            before = set(effect._glow_cache)
            effect.draw(surface, self.waveform, self.fft, 1.2 if tick % 30 < 4 else .2, tick)
            built.append(len(set(effect._glow_cache) - before))
            self.assertLessEqual(effect._glow_pixels, max(lanterns_module._GLOW_CACHE_PIXELS,
                                                          effect._glow_budget))
        self.assertGreater(len(effect._lanterns), 10)
        # Warm-up aside, far fewer sprites are built than lanterns are drawn.
        self.assertLess(sum(built[60:]) / 90, len(effect._lanterns) * 0.25)
        effect.release()
        self.assertEqual(len(effect._glow_cache), 0)

    def test_mobius_is_visible_again_right_after_a_tiny_frame(self):
        host = RenderHost(320, 240)
        effect = host.create(Mobius)
        for size in ((320, 240), (2, 2), (3, 200), (320, 240)):
            host.width, host.height = size
            surface = pygame.Surface(size)
            for tick in range(4):
                surface.fill((0, 0, 0))
                effect.draw(surface, self.waveform, self.fft, 0.4, tick)
            self.assertGreater(effect._fit, 0.0, size)
        lit = int((pygame.surfarray.array3d(surface).max(axis=2) > 12).sum())
        self.assertGreater(lit, 320 * 240 * 0.05)

    def test_lattice_survives_a_frame_smaller_than_its_divisor(self):
        for size in ((1, 1), (2, 5)):
            host = RenderHost(*size)
            effect = host.create(Lattice)
            effect.draw(pygame.Surface(size), self.waveform, self.fft, 0.4, 0)

    def test_lantern_sway_stays_smooth_after_long_uptime(self):
        # Horizontal speed of one lantern, frame to frame, with changing mids.
        roughness = []
        for uptime in (0.0, 3600.0):
            host = RenderHost(160, 120)
            effect = host.create(Lanterns)
            effect.time = uptime
            lantern = max(effect._lanterns, key=lambda item: item["depth"])
            lantern["y"] = 0.0
            xs = []
            for tick in range(120):
                host.mid = .75 + .6 * math.sin(tick / 9)
                effect.draw(self.surface, self.waveform, self.fft, 0.0, tick)
                xs.append(lantern["x"])
            speed = np.diff(xs)
            roughness.append(float(np.abs(np.diff(speed)).mean() / (np.abs(speed).mean() + 1e-12)))
        self.assertLess(roughness[1], roughness[0] * 2 + 0.05)

    def test_real_egl_shader_effects_match_their_cpu_fallback(self):
        # Phason's fallback had no contour bands (a different picture), and
        # Phason's and Plasma's were upside down relative to the shader.
        try:
            import moderngl
            context = moderngl.create_standalone_context(backend='egl', require=330)
        except Exception as exc:
            self.skipTest(f'EGL OpenGL 3.3 context unavailable: {exc}')
        from gl_renderer import GLRenderer
        self.addCleanup(context.release)
        width, height = 192, 108
        renderer = GLRenderer(width, height, ctx=context)
        self.addCleanup(renderer.release)
        surface = pygame.Surface((width, height))
        for cls, limit in ((Phason, 5.0), (PlasmaGL, 9.0), (Ferrofluid, 5.0)):
            host = RenderHost(width, height)
            host.mid, host.treble = 0.5, 0.6
            gpu, cpu = host.create(cls), host.create(cls)
            for tick in range(30):
                beat = 1.2 if tick % 10 < 3 else 0.1
                shaded = gpu.draw_frame(width, height, self.waveform, self.fft, beat, tick,
                                        renderer=renderer)[..., :3].astype(np.int16)
                surface.fill((0, 0, 0))
                cpu.draw(surface, self.waveform, self.fft, beat, tick)
            drawn = pygame.surfarray.array3d(surface).transpose(1, 0, 2).astype(np.int16)
            error = float(np.abs(shaded - drawn).mean())
            mirrored = float(np.abs(shaded - drawn[::-1]).mean())
            self.assertLess(error, limit, cls.__name__)
            self.assertLess(error, mirrored, cls.__name__)
            gpu.release()

    def test_spectrum_waveform_scales_with_the_frame_and_never_whites_out(self):
        square = np.where(np.arange(1024) % 2, 1.0, -1.0).astype(np.float32)
        for size in ((160, 120), (640, 360)):
            host = RenderHost(*size)
            host.treble = 6.0
            effect = host.create(Bars)
            surface = pygame.Surface(size)
            effect.draw(surface, square, np.zeros(512, dtype=np.float32), 0.0, 0)
            pixels = pygame.surfarray.array3d(surface)
            lit_rows = np.flatnonzero(pixels.max(axis=(0, 2)) > 40)
            # The overlay stays within a band around the middle of the frame.
            self.assertGreater(len(lit_rows), 0, size)
            self.assertGreater(lit_rows.min(), size[1] * 0.15, size)
            self.assertLess(lit_rows.max(), size[1] * 0.85, size)
            self.assertLess(float((pixels.min(axis=2) > 250).mean()), 0.05, size)

    def test_flowfield_clock_wraps_without_changing_the_field(self):
        effect = self.host.create(FlowField)
        effect.draw(self.surface, self.waveform, self.fft, 0.2, 0)
        effect._t = 1.37
        first = effect._field_angles(0.3).copy()
        effect._t = 1.37 + CLOCK_WRAP
        again = effect._field_angles(0.3).copy()
        effect._t = 1.37 + CLOCK_WRAP * .37
        moved = effect._field_angles(0.3).copy()
        seam = float(np.abs(first - again).mean())
        self.assertLess(seam, 0.01)
        self.assertGreater(float(np.abs(first - moved).mean()), 0.1)
        effect._t = 86400.0
        effect.draw(self.surface, self.waveform, self.fft, 0.9, 1)
        self.assertLess(effect._t, CLOCK_WRAP)

    def test_plasma_offscreen_adapter_works_without_a_gl_context(self):
        effect = self.host.create(PlasmaGL)
        frame = effect.draw_frame(160, 120, self.waveform, self.fft, 0.4, 0)
        self.assertEqual(frame.shape, (120, 160, 4))
        self.assertGreater(int(frame[..., :3].max()), 40)

    def test_plasma_hue_stays_wrapped(self):
        effect = self.host.create(PlasmaGL)
        effect._hue = 0.9999
        for tick in range(5):
            effect.draw(self.surface, self.waveform, self.fft, 0.4, tick)
        self.assertGreaterEqual(effect._hue, 0.0)
        self.assertLess(effect._hue, 1.0)


if __name__ == "__main__":
    unittest.main()
