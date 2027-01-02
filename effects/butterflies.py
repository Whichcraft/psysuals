"""Butterflies — motes appear, butterflies unfold from them, fly about, find
a partner, dance around each other and part again.

This is the reworked version (built as Butterflies 2), which has replaced the
original. How the butterflies look and move:

  - wings have a rounded outline with a lighter inner field, a dark edge and
    a spot; a flap foreshortens them as seen from above, instead of swinging
    a kite shape around;
  - everything is drawn at full resolution with anti-aliased outlines and
    sub-pixel positions, not enlarged from a half-size canvas;
  - free flight follows a smooth wandering curve with an eased turn rate;
    every wing beat carries the butterfly forward a little, as in a real
    flutter; near the screen edge it turns back in a wide arc, it is never
    stopped at a wall;
  - a pair is guided around a common centre that drifts by itself: the two
    are drawn onto their places softly, circle each other on a breathing
    orbit and beat their wings together. After parting they stay single for
    a while, so the same two do not snap together again at once;
  - butterflies unfold when they emerge and fold away at the end of their
    life; nothing pops in or out, and the colour never jumps.

  Bass   → wing-beat rate and flight speed
  Beat   → wings and spots light up; the dance orbit tightens for a moment
  Mids   → flight speed and the speed of the dance
  Treble → livelier wandering, brighter spots, pairs part sooner
"""
import math

import numpy as np
import pygame

from .base import Effect
from .utils import hsl


def _delta(a, b):
    """Shortest signed angle from a to b."""
    return (b - a + math.pi) % math.tau - math.pi


def _smooth_outline(points, rounds=3):
    """Round a closed polygon by corner cutting (Chaikin)."""
    points = np.asarray(points, dtype=float)
    for _ in range(rounds):
        following = np.roll(points, -1, axis=0)
        cut = np.empty((len(points) * 2, 2))
        cut[0::2] = points * 0.75 + following * 0.25
        cut[1::2] = points * 0.25 + following * 0.75
        points = cut
    return points


# Wing outlines in body units: x points forward, y outward.
# The fore wing is the larger one and is broad where it meets the body.
_FORE = _smooth_outline([(0.34, 0.0), (0.58, 0.30), (0.94, 0.92), (0.84, 1.22), (0.48, 1.14),
                         (0.12, 0.84), (-0.10, 0.42), (-0.14, 0.0)], rounds=2)
_HIND = _smooth_outline([(0.00, 0.0), (-0.04, 0.44), (-0.24, 0.80), (-0.54, 0.86),
                         (-0.78, 0.64), (-0.82, 0.34), (-0.62, 0.08), (-0.32, 0.0)], rounds=2)
_FORE_ROOT, _HIND_ROOT = np.array([0.12, 0.0]), np.array([-0.14, 0.0])
_FORE_SPOT, _HIND_SPOT = np.array([0.66, 0.96]), np.array([-0.56, 0.58])
WING_REACH = float(max(np.abs(_FORE).max(), np.abs(_HIND).max()))


class _Butterfly:
    MAX_TURN = 0.11      # radians per 60 Hz frame while a pair guides it

    def __init__(self, x, y, hue_offset, size, rng):
        self.x, self.y = float(x), float(y)
        self.vx = self.vy = 0.0
        self.heading = float(rng.uniform(0, math.tau))
        self.omega = 0.0                 # eased turn rate
        self.phase = float(rng.uniform(0, math.tau))
        self.hue_offset = hue_offset
        self.size = size
        self.state = 'cocoon'            # cocoon → free ⇄ paired → fading
        self.age = 0.0
        self.grow = 0.0                  # 0 = folded, 1 = full size
        self.glow = 0.0                  # eased: 1 while dancing
        self.bond = 0.0                  # eased: how firmly a pair guides it
        self.single = 0.0                # frames until it may pair again
        self.life = float(rng.uniform(2400, 5400))
        self.partner = None
        self.tempo = float(rng.uniform(0.85, 1.2))
        self.pace = float(rng.uniform(0.85, 1.15))
        self._f = rng.uniform(0.006, 0.016, 2)
        self._s = rng.uniform(0, math.tau, 2)

    def fly(self, bass, mids, treble, pulse, w, h, step):
        """Free flight: a smooth wander with a surge on every wing beat."""
        size = self.size
        self.phase += (0.16 + bass * 0.16 + pulse * 0.07) * self.tempo * step
        turn = ((math.sin(self.age * self._f[0] + self._s[0]) * 0.6
                 + math.sin(self.age * self._f[1] + self._s[1]) * 0.4)
                * (0.020 + treble * 0.012))
        # Near an edge it turns towards the middle, harder the closer it is.
        # The distance is measured from where its wing tips would touch.
        margin = min(w, h) * 0.16
        edge = min(self.x, w - self.x, self.y, h - self.y) - size * (WING_REACH + 0.15)
        near = max(0.0, min(1.5, (margin - edge) / margin))
        if near > 0.0:
            home = math.atan2(h / 2 - self.y, w / 2 - self.x)
            turn += max(-1.0, min(1.0, _delta(self.heading, home))) * 0.11 * near
        self.omega += (turn - self.omega) * (1.0 - 0.86 ** step)
        self.heading += self.omega * step
        surge = 1.0 + 0.35 * max(0.0, math.sin(self.phase))
        speed = size * (0.034 + bass * 0.022 + mids * 0.008) * self.pace * surge * self.grow
        ease = 1.0 - 0.90 ** step
        self.vx += (math.cos(self.heading) * speed - self.vx) * ease
        self.vy += (math.sin(self.heading) * speed - self.vy) * ease
        self.x += self.vx * step
        self.y += self.vy * step

    def follow(self, tx, ty, flap, step):
        """Dance: drawn softly onto the place its pair assigns."""
        self.bond += (1.0 - self.bond) * (1.0 - 0.975 ** step)
        pull = 1.0 - (1.0 - (0.02 + 0.10 * self.bond)) ** step
        nx, ny = self.x + (tx - self.x) * pull, self.y + (ty - self.y) * pull
        if step > 0:
            self.vx, self.vy = (nx - self.x) / step, (ny - self.y) / step
        self.x, self.y = nx, ny
        if math.hypot(self.vx, self.vy) > self.size * 0.002:
            want = math.atan2(self.vy, self.vx)
            swing = _delta(self.heading, want) * (1.0 - 0.86 ** step)
            self.heading += max(-self.MAX_TURN * step, min(self.MAX_TURN * step, swing))
        self.phase += flap * step

    def keep_inside(self, w, h):
        pad = self.size * (WING_REACH + 0.15)
        self.x = max(pad, min(w - pad, self.x))
        self.y = max(pad, min(h - pad, self.y))

    def draw(self, surf, hue, pulse, treble):
        hue = (hue + self.hue_offset) % 1.0
        size = self.size * self.grow
        if self.state == 'cocoon' or size < 2.0:
            radius = max(1.5, self.size * (0.05 + 0.10 * min(1.0, self.age / 45.0)) * max(self.grow, 0.35))
            pygame.draw.circle(surf, hsl(hue, l=0.30), (self.x, self.y), radius * 1.8)
            pygame.draw.circle(surf, hsl(hue, l=0.68), (self.x, self.y), radius)
            return
        # Wings seen from above: a beat makes them narrower, not shorter.
        beat = 0.5 + 0.5 * math.sin(self.phase)
        spread = (0.20 + 0.80 * beat ** 0.8) * (0.35 + 0.65 * self.grow)
        ca, sa = math.cos(self.heading), math.sin(self.heading)
        lift = self.glow * 0.10 + pulse * 0.07

        def place(points, side):
            x, y = points[..., 0] * size, points[..., 1] * size * spread * side
            return np.stack((self.x + x * ca - y * sa, self.y + x * sa + y * ca), axis=-1)

        edge = hsl(hue, l=0.14)
        for outline, root, spot, shift, light in ((_HIND, _HIND_ROOT, _HIND_SPOT, 0.05, 0.36),
                                                  (_FORE, _FORE_ROOT, _FORE_SPOT, 0.0, 0.44)):
            for side in (-1.0, 1.0):
                wing = place(outline, side)
                pygame.draw.polygon(surf, hsl((hue + shift) % 1.0, l=light + lift), wing)
                inner = place(root + (outline - root) * 0.62, side)
                pygame.draw.polygon(surf, hsl((hue + shift + 0.09) % 1.0, l=light + 0.20 + lift), inner)
                pygame.draw.aalines(surf, edge, True, wing)
                dot = place(spot, side)
                radius = max(1.0, size * 0.085 * math.sqrt(spread))
                shine = min(255, int(150 + 70 * self.glow + 60 * treble + 40 * pulse))
                pygame.draw.circle(surf, (shine, shine, shine), (float(dot[0]), float(dot[1])), radius)
        # Body, head and antennae.
        tail = (self.x - ca * size * 0.60, self.y - sa * size * 0.60)
        head = (self.x + ca * size * 0.42, self.y + sa * size * 0.42)
        pygame.draw.line(surf, hsl(hue, l=0.20), tail, head, max(2, int(round(size * 0.13))))
        pygame.draw.circle(surf, hsl(hue, l=0.26), head, max(1.5, size * 0.09))
        for side in (-0.45, 0.45):
            tip = (head[0] + math.cos(self.heading + side) * size * 0.42,
                   head[1] + math.sin(self.heading + side) * size * 0.42)
            pygame.draw.aaline(surf, hsl(hue, l=0.45), head, tip)


class _Pair:
    """Two butterflies circling a centre that drifts by itself."""

    def __init__(self, a, b, rng):
        self.a, self.b, self._rng = a, b, rng
        self.age = 0.0
        self.x, self.y = (a.x + b.x) * 0.5, (a.y + b.y) * 0.5
        self.heading = float(rng.uniform(0, math.tau))
        # Start on the line between them, so nobody has to cross over.
        self.orbit = math.atan2(a.y - b.y, a.x - b.x)
        self.turn = float(rng.choice([-1.0, 1.0]))
        self.radius = float(rng.uniform(1.5, 2.1)) * (a.size + b.size) * 0.5
        self.break_at = float(rng.integers(360, 900))
        self._seed = float(rng.uniform(0, math.tau))
        a.partner, b.partner = b, a
        a.state = b.state = 'paired'

    def part(self, single=300.0):
        for butterfly in (self.a, self.b):
            butterfly.partner = None
            butterfly.state = 'free'
            butterfly.bond = 0.0
            butterfly.single = single

    def update(self, bass, mids, treble, pulse, w, h, step):
        self.age += step
        if self.age > self.break_at and self._rng.random() < (0.012 + treble * 0.010) * step:
            self.part()
            return False
        size = (self.a.size + self.b.size) * 0.5
        radius = self.radius * (1.0 + 0.22 * math.sin(self.age * 0.021 + self._seed)) * (1.0 - 0.15 * pulse)
        self.orbit += self.turn * (0.022 + mids * 0.014 + pulse * 0.018) * step
        # The centre wanders slowly and keeps the whole dance inside the frame.
        self.heading += math.sin(self.age * 0.009 + self._seed) * 0.012 * step
        reach = self.radius * 1.22 + size * (WING_REACH + 0.2)
        margin = reach + min(w, h) * 0.06
        edge = min(self.x, w - self.x, self.y, h - self.y)
        if edge < margin:
            home = math.atan2(h / 2 - self.y, w / 2 - self.x)
            self.heading += _delta(self.heading, home) * (1.0 - 0.92 ** step)
        drift = size * (0.010 + bass * 0.008)
        self.x = max(reach, min(w - reach, self.x + math.cos(self.heading) * drift * step))
        self.y = max(reach, min(h - reach, self.y + math.sin(self.heading) * drift * step))
        c, s = math.cos(self.orbit) * radius, math.sin(self.orbit) * radius
        # One wing-beat rate for both, and their phases drift together.
        flap = 0.17 + bass * 0.16 + pulse * 0.07
        self.a.follow(self.x + c, self.y + s, flap, step)
        self.b.follow(self.x - c, self.y - s, flap, step)
        gap = _delta(self.a.phase, self.b.phase) * (1.0 - 0.94 ** step) * 0.5
        self.a.phase += gap
        self.b.phase -= gap
        return True


class Butterflies(Effect):
    TIME_BASED = True
    TRAIL_ALPHA = 70             # a short, soft trail behind the wings
    MAX_POPULATION = 12
    MAX_PAIRS = 6
    SIZE = 0.070                 # body unit in shorter screen sides
    SPAWN_EVERY = 26             # frames between new motes
    EMERGE_AFTER = 45            # frames a mote glows before it unfolds
    PAIR_RANGE = 5.0             # body units within which two may pair

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._rng = self.rng
        self._hue = float(self._rng.random())
        self._butterflies = []
        self._pairs = []
        self._spawn_cd = 0.0
        self._size = None

    def _resize(self, size):
        if self._size is not None and self._size != size:
            sx, sy = size[0] / self._size[0], size[1] / self._size[1]
            grow = min(size) / min(self._size)
            for butterfly in self._butterflies:
                butterfly.x *= sx
                butterfly.y *= sy
                butterfly.vx *= sx
                butterfly.vy *= sy
                butterfly.size *= grow
            for pair in self._pairs:
                pair.x *= sx
                pair.y *= sy
                pair.radius *= grow
        self._size = size

    def _spawn(self, w, h, step):
        self._spawn_cd -= step
        if len(self._butterflies) >= self.MAX_POPULATION or self._spawn_cd > 0:
            return
        self._spawn_cd = self.SPAWN_EVERY
        margin = min(w, h) * 0.20
        size = min(w, h) * self.SIZE * float(self._rng.uniform(0.8, 1.2))
        self._butterflies.append(_Butterfly(
            self._rng.uniform(margin, max(margin + 1, w - margin)),
            self._rng.uniform(margin, max(margin + 1, h - margin)),
            float(self._rng.random()) * 0.45, size, self._rng))

    def _pair_up(self):
        free = [b for b in self._butterflies
                if b.state == 'free' and b.single <= 0 and b.grow > 0.9 and b.life > 600]
        for a in free:
            if len(self._pairs) >= self.MAX_PAIRS:
                break
            if a.partner is not None:
                continue
            near = [b for b in free if b is not a and b.partner is None
                    and math.hypot(a.x - b.x, a.y - b.y) < self.PAIR_RANGE * (a.size + b.size) * 0.5]
            if near:
                self._pairs.append(_Pair(a, min(near, key=lambda q: math.hypot(a.x - q.x, a.y - q.y)),
                                         self._rng))

    def _draw(self, surf, waveform, fft, beat, tick):
        w, h = size = surf.get_size()
        self._resize(size)
        step = self._frame_step()
        motion, light = self._audio_response(beat)
        bass, mids = float(min(motion[0], 1.5)), float(min(motion[1], 1.5))
        pulse, treble = float(min(light[0], 1.2)), float(min(light[2], 1.2))
        self._hue = (self._hue + (0.0010 + treble * 0.0005) * step) % 1.0
        self._spawn(w, h, step)
        self._pair_up()
        self._pairs = [pair for pair in self._pairs
                       if pair.update(bass, mids, treble, pulse, w, h, step)]
        alive = []
        for b in self._butterflies:
            b.age += step
            b.single = max(0.0, b.single - step)
            if b.state == 'cocoon':
                b.grow += (0.35 - b.grow) * (1.0 - 0.95 ** step)
                if b.age > self.EMERGE_AFTER:
                    b.state = 'free'
            elif b.state == 'fading':
                b.grow *= 0.955 ** step
                b.fly(bass, mids, treble, pulse, w, h, step)
            else:
                b.grow += (1.0 - b.grow) * (1.0 - 0.965 ** step)
                if b.state == 'free':
                    b.fly(bass, mids, treble, pulse, w, h, step)
                    b.life -= step
                    if b.life <= 0:
                        b.state = 'fading'
            b.glow += ((1.0 if b.state == 'paired' else 0.0) - b.glow) * (1.0 - 0.96 ** step)
            b.keep_inside(w, h)
            if b.state != 'fading' or b.grow > 0.05:
                alive.append(b)
        self._butterflies = alive
        # Dancers on top of the others, larger ones above smaller ones.
        for b in sorted(self._butterflies, key=lambda q: (q.state == 'paired', q.size)):
            b.draw(surf, self._hue, pulse, treble)

    def release(self):
        self._butterflies.clear()
        self._pairs.clear()
