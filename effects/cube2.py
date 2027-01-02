"""Cube 2 — Cube rebuilt for smooth motion.

One rigid body: a wireframe cube with a smaller cube fixed inside it. Both
turn together as one piece, so no edge ever moves against another. It stands
next to Cube for comparison.

What keeps it a cube at every moment:

  - the two cubes share one rotation and one size factor;
  - the camera is far away, so the perspective is weak and opposite faces
    stay almost the same size instead of stretching as the cube turns;
  - nothing is kicked: the tumble has one speed that glides up and down with
    the music, and each axis drifts slowly;
  - a strong beat may reverse the tumble: the speed then eases through zero
    into the other direction, and the direction is kept for a few seconds;
  - a beat swells the size along an eased curve without a spring bounce;
  - every line is anti-aliased and drawn at sub-pixel positions over a soft
    glow, far edges first and dimmer.

Both cubes leave trailing lines: the frame fades slowly, so the edges of the
last moments stay visible behind the cube.

  Bass   → tumble speed and resting size
  Beat   → an eased swell of the whole body, brighter lines; a strong beat
           may reverse the tumble
  Mids   → tumble speed
  Treble → line brightness of the inner cube
"""
import math

import numpy as np
import pygame

from .base import Effect
from .utils import hsl


class Cube2(Effect):
    TIME_BASED = True
    TRAIL_ALPHA = 20         # slow fade: both cubes leave trailing lines
    # Tumble per 60 Hz frame and axis in silence; the music scales all three.
    SPIN = (0.0046, 0.0061, 0.0025)
    SPEED_MAX = 2.6          # highest factor on SPIN
    SCALE_MAX = 1.22
    CAMERA = 24.0            # far camera: weak perspective, the cube keeps its shape
    # Focal length in shorter screen sides. Small enough that the largest
    # cube fits a landscape frame in every orientation, so the fit below
    # never has to rescale it while it turns.
    FOV = 4.7
    # A beat rise above FLIP_RISE reverses the tumble with probability
    # FLIP_ODDS, at most once per FLIP_HOLD frames. TURN_RATE is the share of
    # the way to the new direction covered per 60 Hz frame.
    FLIP_RISE = 0.35
    FLIP_ODDS = 0.5
    FLIP_HOLD = 240
    TURN_RATE = 0.02
    INNER = 0.46             # size of the inner cube relative to the outer one

    VERTS = np.array([
        [-1, -1, -1], [1, -1, -1], [1, 1, -1], [-1, 1, -1],
        [-1, -1, 1], [1, -1, 1], [1, 1, 1], [-1, 1, 1],
    ], dtype=float)
    EDGES = np.array([(0, 1), (1, 2), (2, 3), (3, 0), (4, 5), (5, 6), (6, 7), (7, 4),
                      (0, 4), (1, 5), (2, 6), (3, 7)])

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.rx = self.ry = self.rz = 0.0
        self.time = 0.0
        self.hue = float(self.rng.random())
        self.speed = 1.0
        self.scale = 1.0
        self.pulse = 0.0
        self.direction = 1.0     # tumble direction the music last chose
        self.turn = 1.0          # eased direction, -1 .. 1
        self._flip_cd = 0.0
        self._beat_prev = 0.0

    @staticmethod
    def _rotation(ax, ay, az):
        cx, sx = math.cos(ax), math.sin(ax)
        cy, sy = math.cos(ay), math.sin(ay)
        cz, sz = math.cos(az), math.sin(az)
        rx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]])
        ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
        rz = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]])
        return rx @ ry @ rz

    def _advance(self, beat):
        motion, light = self._audio_response(beat)
        bass, mid, high = (float(min(v, 1.5)) for v in motion)
        step = self._frame_step()
        motion_scale = self._profile_response()[0]
        self.time += step / 60.0
        self.hue = (self.hue + 0.0016 * step) % 1.0
        # One eased speed for the whole tumble; no kicks.
        target = min(self.SPEED_MAX, 1.0 + bass * 1.5 + mid * 0.8)
        self.speed = self._smooth(self.speed, target, 0.05)
        # A strong beat may turn the tumble around; it eases through zero.
        rise = beat - self._beat_prev
        self._beat_prev = beat
        self._flip_cd = max(0.0, self._flip_cd - step)
        if rise > self.FLIP_RISE and self._flip_cd <= 0.0:
            self._flip_cd = self.FLIP_HOLD
            if self.rng.random() < self.FLIP_ODDS:
                self.direction = -self.direction
        self.turn = self._smooth(self.turn, self.direction, self.TURN_RATE)
        turn = self.speed * self.turn * step * motion_scale
        t = self.time
        self.rx += self.SPIN[0] * turn * (1.0 + 0.35 * math.sin(t * 0.21))
        self.ry += self.SPIN[1] * turn * (1.0 + 0.30 * math.sin(t * 0.17 + 2.0))
        self.rz += self.SPIN[2] * turn * (1.0 + 0.45 * math.sin(t * 0.13 + 4.0))
        # The beat swells the size along an eased curve: fast up, slow down.
        level = float(min(light[0], 1.2))
        self.pulse = self._smooth(self.pulse, level, 0.30 if level > self.pulse else 0.07)
        rest = 1.0 + bass * 0.06 + self.pulse * 0.15
        self.scale = self._smooth(self.scale, min(self.SCALE_MAX, rest), 0.22)
        return float(min(light[2], 1.0))

    def _bodies(self):
        """Return (vertices, hue offset, brightness, line width, inner) per cube."""
        main = self._rotation(self.rx, self.ry, self.rz)
        outer = (main @ (self.VERTS * self.scale).T).T
        # The inner cube is the outer one scaled down: the same rotation.
        return [(outer, 0.0, 1.0, 2, False),
                (outer * self.INNER, 0.5, 0.85, 1, True)]

    def _project(self, verts, size):
        """Perspective projection to float screen coordinates, plus depth."""
        width, height = size
        fov = min(width, height) * self.FOV
        z = verts[:, 2] + self.CAMERA
        points = np.column_stack((verts[:, 0] * fov / z + width / 2.0,
                                  verts[:, 1] * fov / z + height / 2.0))
        return points, verts[:, 2]

    def _draw(self, surf, waveform, fft, beat, tick):
        high = self._advance(float(np.clip(np.nan_to_num(beat), 0.0, 2.0)))
        size = surf.get_size()
        bodies = self._bodies()
        projected = [self._project(verts, size) for verts, *_ in bodies]
        # One common, uniform fit keeps the body inside the frame on any aspect.
        points = self._fit_viewport(np.concatenate([p for p, _ in projected]), *size)
        wide = min(size) >= 1400
        lines = []
        first = 0
        for (verts, hue_off, bright, weight, inner), (_, depth) in zip(bodies, projected):
            body = points[first:first + len(verts)]
            first += len(verts)
            for edge, (a, b) in enumerate(self.EDGES):
                z = (depth[a] + depth[b]) * 0.5
                # Far edges are dimmer: -1 (near) .. 1 (far) over the scene.
                shade = 1.0 - 0.30 * max(-1.0, min(1.0, z / 1.8))
                light = (0.36 + self.pulse * 0.20 + (high * 0.12 if inner else 0.0)) * bright * shade
                hue = (self.hue + hue_off + edge / len(self.EDGES) * 0.35) % 1.0
                lines.append((z, hue, min(0.78, light), weight + (1 if wide else 0),
                              body[a], body[b]))
        # Far to near, so near edges lie on top.
        lines.sort(key=lambda line: -line[0])
        for _, hue, light, weight, start, end in lines:
            start, end = (float(start[0]), float(start[1])), (float(end[0]), float(end[1]))
            # Soft glow under a sharp anti-aliased core.
            pygame.draw.line(surf, hsl(hue, l=light * 0.30), start, end, weight + 2)
            if weight > 1:
                pygame.draw.line(surf, hsl(hue, l=light * 0.75), start, end, weight)
            pygame.draw.aaline(surf, hsl(hue, l=light), start, end)
