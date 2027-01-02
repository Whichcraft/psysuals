"""Lissajous 2 — the Lissajous pattern with better lines.

The pattern is the one of Lissajous: the same 3:2:5 knot trail, the same
three copies at 0 / 120 / 240 degrees, the same head points and the same
motion and response to the music. It stands next to Lissajous for comparison.
Only the way the lines are drawn differs, so that they no longer cover each
other:

  - no wide glow strokes: Lissajous draws a dim stroke up to 30 pixels wide
    under every line, and those strokes flood the crossings;
  - the segments of all three copies are painted far to near, each over a
    slightly wider black stroke, so at a crossing the near line passes
    cleanly over the far one;
  - the line is thin at the tail and grows evenly to the head, with the same
    thickness in every direction;
  - the frame is cleared every frame, so no ghost lines remain.

It is drawn a little larger than Lissajous (FOV against 0.52) and never
leaves the screen: when bass swells the knot so far that its outermost
possible point would pass REACH_MAX of the way to the nearer screen edge,
the view is scaled back by exactly that much.
"""
import math
from collections import deque

import numpy as np
import pygame

from .base import Effect
from .utils import hsl, _hsl_batch


class Lissajous2(Effect):
    TIME_BASED = True
    TRAIL_ALPHA = 0
    TRAIL = 1400             # samples kept, as in Lissajous
    STRIDE = 2               # every STRIDE-th sample becomes a line vertex
    N_SYM = 3
    FOV = 0.60               # focal length in shorter screen sides
    CAMERA = 3.4
    REACH_MAX = 0.91         # largest radius, in shorter half-sides

    @classmethod
    def view_scale(cls, scale):
        """Focal length (in shorter screen sides) that keeps a knot of this
        size inside the frame. Every trail point lies within sqrt(3) * scale
        of the centre; seen from the camera such a sphere reaches
        R / sqrt(CAMERA^2 - R^2) focal lengths from the screen centre."""
        radius = min(math.sqrt(3.0) * scale, cls.CAMERA * 0.95)
        reach = radius / math.sqrt(cls.CAMERA ** 2 - radius ** 2) * cls.FOV
        return cls.FOV * min(1.0, cls.REACH_MAX * 0.5 / reach)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.hue = 0.0
        self.t = 0.0
        self.rx = 0.0
        self.ry = 0.0
        self.rvx = 0.006
        self.rvy = 0.009
        self.hist = deque(maxlen=self.TRAIL)
        self.dx = 0.0
        self.dy = math.pi / 2
        self.dz = math.pi / 4
        self.scale = 1.0
        self._sample_credit = 0.0
        self._samples = 0        # samples taken so far; fixes the vertex choice

    def _advance(self, beat):
        """Motion and trail sampling, identical to Lissajous."""
        step = self._frame_step()
        motion, light = self._audio_response(beat)
        bass, mid, high = motion
        motion_scale, accent = self._profile_response()
        self.hue += (0.006 + light[0] * 0.02) * step
        self.dx += (0.0003 + bass * 0.0002) * step
        self.dz += (0.0002 + high * 0.0002) * step
        bpm_scale = max(0.7, min(1.5, self.frame.bpm / 138.0)) if self.frame.bpm > 60 else 1.0
        speed = (0.010 + bass * 0.004 + mid * 0.002) * bpm_scale * motion_scale
        previous_t = self.t
        self.t += speed * step
        # Sample trails at 60 Hz, so their duration is independent of render FPS.
        credit = self._sample_credit
        first = 1.0 - credit
        count = int(credit + step + 1e-9)
        for i in range(count):
            t = previous_t + speed * (first + i)
            self.hist.append((math.sin(3 * t + self.dx), math.sin(2 * t + self.dy),
                              math.sin(5 * t + self.dz)))
        self._samples += count
        self._sample_credit = max(0.0, credit + step - count)
        self.scale = self._smooth(self.scale, 1.0 + bass * 0.18, 0.08)
        self.rvx = self._smooth(self.rvx, 0.006 + bass * 0.008 + mid * 0.003, 0.06)
        self.rvy = self._smooth(self.rvy, 0.009 + bass * 0.010 + mid * 0.004, 0.06)
        self.rx += self.rvx * step * motion_scale
        self.ry += self.rvy * step * motion_scale
        return float(light[0]) * accent, float(high)

    def _trail(self, size):
        """Projected trail of the first copy: x, y offsets from the centre,
        depth and age (0 = tail, 1 = head) of every line vertex."""
        n = len(self.hist)
        # Vertices keep their place in the trail from frame to frame: the
        # choice follows the running sample number, not the deque position.
        offset = (self._samples - n) % self.STRIDE
        index = np.arange((-offset) % self.STRIDE, n, self.STRIDE)
        if not len(index) or index[-1] != n - 1:
            index = np.append(index, n - 1)      # the head is always a vertex
        points = np.array(self.hist)[index] * self.scale
        px, py, pz = points[:, 0], points[:, 1], points[:, 2]
        cx, sx = math.cos(self.rx), math.sin(self.rx)
        cy, sy = math.cos(self.ry), math.sin(self.ry)
        y2 = py * cx - pz * sx
        z2 = py * sx + pz * cx
        x3 = px * cy + z2 * sy
        z3 = -px * sy + z2 * cy
        fov = min(size) * self.view_scale(self.scale)
        zcam = np.maximum(z3 + self.CAMERA, 0.75)
        return x3 * fov / zcam, y2 * fov / zcam, z3, index / max(1, n - 1)

    def _draw(self, surf, waveform, fft, beat, tick):
        pulse, high = self._advance(beat)
        if len(self.hist) < 2:
            return
        W, H = size = surf.get_size()
        raw_x, raw_y, depth, age = self._trail(size)
        count = len(raw_x)
        cx, cy = W // 2, H // 2
        unit = max(1.0, min(size) / 420.0)
        # Treble still brightens the line towards the head.
        bright = min(0.90 + pulse * 0.08 + high * 0.14, 0.98)
        seg_age = (age[1:] + age[:-1]) * 0.5
        seg_depth = (depth[1:] + depth[:-1]) * 0.5
        # Far parts a little dimmer, so depth reads without a glow.
        shade = 1.0 - 0.25 * np.clip(seg_depth / 1.8, -1.0, 1.0)
        light = (0.16 + seg_age * (bright - 0.16)) * shade / 1.25
        thick = unit * (0.8 + 2.4 * seg_age)
        gap = max(2.0, unit * 1.8)
        limit = min(W, H) * 0.10
        order = np.argsort(-seg_depth).tolist()      # far to near
        line = pygame.draw.line

        copies = []
        for sym in range(self.N_SYM):
            angle = sym / self.N_SYM * math.tau
            ca, sa = math.cos(angle), math.sin(angle)
            x = cx + raw_x * ca - raw_y * sa
            y = cy + raw_x * sa + raw_y * ca
            dx, dy = np.abs(np.diff(x)), np.abs(np.diff(y))
            length = np.hypot(dx, dy)
            # pygame measures a line's width along x or y, so a diagonal
            # stroke comes out thinner; the factor restores the thickness.
            slant = np.clip(length / np.maximum(np.maximum(dx, dy), 1e-6), 1.0, 1.4143)
            colours = _hsl_batch((self.hue + sym / self.N_SYM * 0.33 + seg_age * 0.55) % 1.0,
                                 l=light).tolist()
            copies.append((np.column_stack((x, y)).tolist(), colours,
                           np.maximum(1, np.round(thick * slant)).astype(int).tolist(),
                           np.maximum(3, np.round((thick + 2.0 * gap) * slant)).astype(int).tolist(),
                           # Never bridge a discontinuity with a long line.
                           (length <= limit).tolist()))

        last = count - 2
        for k in order:
            for pts, colours, widths, gaps, ok in copies:
                if not ok[k]:
                    continue
                # The black stroke cuts a gap into everything behind this
                # segment; it also clips its two neighbours along the trail,
                # which are redrawn with it.
                line(surf, (0, 0, 0), pts[k], pts[k + 1], gaps[k])
                if k > 0 and ok[k - 1]:
                    line(surf, colours[k - 1], pts[k - 1], pts[k], widths[k - 1])
                if k < last and ok[k + 1]:
                    line(surf, colours[k + 1], pts[k + 1], pts[k + 2], widths[k + 1])
                line(surf, colours[k], pts[k], pts[k + 1], widths[k])

        # Head points, as in Lissajous.
        hx, hy = raw_x[-1], raw_y[-1]
        for sym in range(self.N_SYM):
            angle = sym / self.N_SYM * math.tau
            ca, sa = math.cos(angle), math.sin(angle)
            head = (int(cx + hx * ca - hy * sa), int(cy + hx * sa + hy * ca))
            r = max(3, int(7 + pulse * 5.0 + high * 3.0))
            pygame.draw.circle(surf, hsl((self.hue + sym * 0.33) % 1.0, l=0.88), head, r)
            pygame.draw.circle(surf, (255, 255, 255), head, max(1, r // 3))
            if pulse > 0.3 or high > 0.4:
                pygame.draw.circle(surf,
                                   hsl((self.hue + sym * 0.33 + 0.5) % 1.0,
                                       l=0.45 + pulse * 0.25 + high * 0.15),
                                   head, max(2, int(r * (1.5 + high * 0.8))), 2)
