"""Aurora — curtains of northern light over a dark sky.

Rebuilt on the ChromaWeave field engine. Four curtains hang one behind the
other. Each has a sharp, bright lower hem that is folded into slow waves, and
above it the light rises in fine vertical rays and fades out. The colour runs
from green at the hem through teal and blue to violet at the top, and the
whole palette wanders slowly. Where the pleats bunch up, the light is
brighter, as on a curtain seen edge-on.

  Bass   → the folds billow: the hems swing higher and wider
  Bands  → each curtain's height and brightness follows its own band
           (bass, mids, treble, and their mean for the rear curtain)
  Beat   → a surge of light runs across the sky from left to right
  Mids   → drift speed of the folds
  Treble → shimmer speed and contrast of the rays, glints low in the curtains
"""
import math

import numpy as np

from .utils import CLOCK_WRAP
from .field_engine import AnalyticField, BeatRing, add_hue, smoothstep, tonemap


# Per curtain: hem height, horizontal scale, fold phase, drift speed, hue offset.
_CURTAINS = ((-0.52, 1.00, 0.0, 1.00, 0.00),
             (-0.26, 1.18, 1.9, -0.82, -0.07),
             (0.02, 0.86, 3.7, 0.67, 0.08),
             (0.26, 1.34, 5.2, -0.55, -0.13))

_FRAGMENT_SHADER = """
#version 330 core
out vec4 fragColor;
uniform vec2 u_resolution;
uniform float u_time, u_shimmer, u_hue, u_billow, u_high, u_pulse, u_accent,
              u_ring, u_ring_amp;
uniform vec4 u_amp;

vec3 weaveColour(float hue) {
    return 0.5 + 0.5*cos(6.2831853*(hue + vec3(0.0,0.3333,0.6667)));
}
void main() {
    vec2 p = vec2(2.0*gl_FragCoord.x-u_resolution.x,
                  2.0*gl_FragCoord.y-u_resolution.y)/u_resolution.y;
    const vec4 HEM = vec4(%HEM%);
    const vec4 WIDE = vec4(%WIDE%);
    const vec4 PHASE = vec4(%PHASE%);
    const vec4 DRIFT = vec4(%DRIFT%);
    const vec4 TINT = vec4(%TINT%);
    // Night sky: darker at the top, a faint glow along the horizon.
    vec3 colour=vec3(0.004,0.008,0.022)+vec3(0.000,0.020,0.024)*exp(-(p.y+1.0)*2.6);
    float sparkleGain=u_high*0.45*u_accent;
    float billow=1.0+u_billow*0.85;
    // The beat surge: a soft band of light travelling along x.
    float band=p.x-u_ring;
    float surge=1.0+u_ring_amp*1.6*exp(-band*band*2.2);
    for(int i=3;i>=0;--i) {
        float layer=float(i);
        float t=u_time*DRIFT[i];
        // Folded horizontal coordinate: the curtain hangs in pleats.
        float a1=p.x*1.31+t*0.50+PHASE[i], a2=p.x*3.07-t*0.83+PHASE[i]*1.7;
        float xw=p.x*WIDE[i]+0.34*sin(a1)+0.13*sin(a2);
        // Where the pleats bunch up the curtain is seen edge-on and is brighter.
        float stretch=1.0+(0.4454*cos(a1)+0.3991*cos(a2))/WIDE[i];
        float fold=1.25/(0.45+max(stretch,0.0));
        float hem=HEM[i]+billow*(0.190*sin(xw*1.13+t*0.41+PHASE[i])
                                +0.085*sin(xw*2.71-t*0.66+PHASE[i]*2.3));
        float h=p.y-hem;
        float reach=0.58+u_amp[i]*0.46;
        float body=smoothstep(-0.015,0.030,h)*exp(-max(h,0.0)/reach*2.1);
        float ray=0.5+0.5*sin(xw*23.0+u_shimmer*DRIFT[i]+layer*2.1
                              +2.6*sin(xw*4.3-t*0.57+PHASE[i]));
        float fine=0.5+0.5*sin(xw*61.0-u_shimmer*1.7+layer);
        float rays=0.22+0.58*ray*ray+(0.12+0.22*u_high)*fine;
        float edge=exp(-h*h*2600.0)*(0.30+0.70*ray);
        float gain=(0.40+u_amp[i]*0.66)/(1.0+layer*0.22);
        float light=(body*rays*gain+edge*(0.34+u_pulse*0.34*u_accent)/(1.0+layer*0.3))*fold*surge;
        float hue=u_hue+TINT[i]-max(h,0.0)*0.78;
        colour+=weaveColour(hue)*light;
        if(sparkleGain>0.0001 && body>0.002) {
            // Irregular glints low in the curtain.
            float sparkle=pow(max(0.0,sin(xw*47.0+u_shimmer*2.3+layer*1.9)
                                      *sin(xw*13.7-u_shimmer*1.1+layer)),8.0);
            colour+=vec3(0.75,1.0,0.9)*sparkle*body*body*sparkleGain;
        }
    }
    colour/=1.0+dot(p,p)*0.10;
    fragColor=vec4(1.0-exp(-colour*1.7),1.0);
}
"""
for _name, _column in zip(("HEM", "WIDE", "PHASE", "DRIFT", "TINT"), zip(*_CURTAINS)):
    _FRAGMENT_SHADER = _FRAGMENT_SHADER.replace(f"%{_name}%", ",".join(repr(float(v)) for v in _column))


def _aurora_rgb(x, y, uniforms):
    """Same analytic field as GLSL, evaluated on one bounded CPU row tile."""
    time, shimmer = uniforms['u_time'], uniforms['u_shimmer']
    accent = uniforms['u_accent']
    colour = np.empty(np.broadcast(x, y).shape+(3,), dtype=np.float32)
    glow = np.exp(-(y+1.)*2.6)
    colour[..., 0] = .004
    colour[..., 1] = .008+.020*glow
    colour[..., 2] = .022+.024*glow
    gain_sparkle = uniforms['u_high']*.45*accent
    billow = 1.+uniforms['u_billow']*.85
    band = x-uniforms['u_ring']
    surge = 1.+uniforms['u_ring_amp']*1.6*np.exp(-band*band*2.2)
    for layer in (3, 2, 1, 0):
        hem0, wide, phase, drift, tint = _CURTAINS[layer]
        t = time*drift
        a1, a2 = x*1.31+t*.50+phase, x*3.07-t*.83+phase*1.7
        xw = x*wide+.34*np.sin(a1)+.13*np.sin(a2)
        stretch = 1.+(.4454*np.cos(a1)+.3991*np.cos(a2))/wide
        fold = 1.25/(.45+np.maximum(stretch, 0.))
        hem = hem0+billow*(.190*np.sin(xw*1.13+t*.41+phase)+.085*np.sin(xw*2.71-t*.66+phase*2.3))
        h = y-hem
        above = np.maximum(h, 0.)
        reach = .58+uniforms['u_amp'][layer]*.46
        body = smoothstep(-.015, .030, h)*np.exp(-above/reach*2.1)
        ray = .5+.5*np.sin(xw*23.+shimmer*drift+layer*2.1+2.6*np.sin(xw*4.3-t*.57+phase))
        fine = .5+.5*np.sin(xw*61.-shimmer*1.7+layer)
        rays = .22+.58*ray*ray+(.12+.22*uniforms['u_high'])*fine
        edge = np.exp(-h*h*2600.)*(.30+.70*ray)
        gain = (.40+uniforms['u_amp'][layer]*.66)/(1.+layer*.22)
        light = (body*rays*gain+edge*(.34+uniforms['u_pulse']*.34*accent)/(1.+layer*.3))*fold*surge
        add_hue(colour, uniforms['u_hue']+tint-above*.78, light)
        if gain_sparkle > 1e-4:
            sparkle = (np.maximum(0., np.sin(xw*47.+shimmer*2.3+layer*1.9)
                                  * np.sin(xw*13.7-shimmer*1.1+layer))**8
                       * body*body*gain_sparkle)
            for channel, shade in enumerate((.75, 1., .9)):
                colour[..., channel] += sparkle*shade
    colour /= (1.+(x*x+y*y)*.10)[..., None]
    return tonemap(colour, 1.7)


class Aurora(AnalyticField):
    FRAGMENT_SHADER = _FRAGMENT_SHADER
    CPU_FIELD = staticmethod(_aurora_rgb)
    # Four curtain layers: large screens shade 1280x720, as ChromaWeave.
    LARGE_SCREEN_GL_PIXELS = 1280 * 720
    # The palette wanders around this hue (green in the engine's palette)
    # by +/- HUE_SWING, so the hems stay between yellow-green and teal.
    HUE_CENTRE = .66
    HUE_SWING = .09

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._time = float(self.rng.random())*40.
        self._shimmer = 0.
        self._wander = float(self.rng.random())*math.tau
        self._nudge = 0.         # hue push from beats; decays
        self._billow = 0.
        self._amp = np.zeros(4)
        # The surge crosses a 16:9 frame (x = -1.78 .. 1.78) in about 1.5 s.
        self._ring = BeatRing(-2.4, 2.6, 2.6)

    def _advance(self, beat):
        motion, light = self._audio_response(beat)
        step = self._frame_step()
        dt = step/60.
        motion_scale, accent = self._profile_response()
        bass, mid, high = (float(min(v, 1.5)) for v in motion)
        pulse = float(light[0])
        # The drift clock meets two factors in whole hundredths, hence 100 x 100.
        self._time = (self._time + dt*motion_scale*(.55+mid*.75+bass*.30)) % (CLOCK_WRAP*100.)
        self._shimmer = (self._shimmer + dt*(1.1+float(light[2])*4.0+pulse*1.2)) % CLOCK_WRAP
        self._wander = (self._wander+dt*.045) % math.tau
        self._billow += (min(1.5, bass*1.15)-self._billow)*(1.-.94**step)
        bands = np.array([light[0], light[1], light[2], np.mean(light)], dtype=float)
        self._amp = self._smooth(self._amp, np.clip(bands, 0., 1.5), .10)
        before = self._ring.amp
        ring, ring_amp = self._ring.update(pulse, dt)
        if ring_amp > before:
            # A launched surge also pushes the palette a little.
            self._nudge = min(.12, self._nudge+.03)
        self._nudge *= .5**dt
        hue = self.HUE_CENTRE+self.HUE_SWING*math.sin(self._wander)+self._nudge
        return dict(u_time=self._time, u_shimmer=self._shimmer, u_hue=hue,
                    u_billow=self._billow, u_high=float(light[2]), u_pulse=pulse,
                    u_accent=accent, u_ring=ring, u_ring_amp=ring_amp,
                    u_amp=tuple(float(v) for v in self._amp))
