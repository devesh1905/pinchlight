"""Draws one body of the bar: an island of ink, frosted glass, or a notch grown out of the edge of the screen. One shader for all,
so that every look can flow into every other. Sizes are pixels; y goes down.
"""
import ctypes
import math
from ctypes import byref
from dataclasses import dataclass, field

import numpy as np

from . import glass

BODY = """#version 330 core
in vec2 at, px; out vec4 color;
uniform vec4 body;              // middle, half size
uniform vec4 form;              // radius, how square its corners are (2 = round), how much it hangs on the edge above, size of one design point
uniform vec4 look;              // glass 0..1, backdrop known 0..1, shadow, all of it
uniform vec4 veil, from;        // what colours the glass; where the backdrop lies
uniform sampler2D back, new, old;
uniform vec4 pn, po, show;      // places of the new and the old words; (strength, blur) of both
uniform vec4 dot1, dotc;        // camera light: middle, radius, glow; colour
uniform vec4 two, twoc;         // two drops as thumb and finger: middle, half their distance, radius; colour
const vec2 SUN = vec2(-.45, -.89);

float melt(float a, float b, float k) { float h = max(k - abs(a - b), 0) / k; return min(a, b) - h * h * k * .25; }
float plain(vec2 p) {
    vec2 q = abs(p - body.xy) - body.zw + form.x, m = max(q, 0);
    float d = (m.x > 0 && m.y > 0 ? pow(pow(m.x, form.y) + pow(m.y, form.y), 1 / form.y) : max(m.x, m.y)) + min(max(q.x, q.y), 0) - form.x;
    return d;
}
float field(vec2 p) {
    float d = plain(p);
    return form.z > .01 ? melt(d, p.y + (1 - form.z) * 90 * form.w, 20 * form.w) : d;
}
vec3 behind(vec2 p) { p = clamp((p - from.xy) / from.zw, 0, 1); return textureLod(back, vec2(p.x, 1 - p.y), 2.).rgb; }
void lay(inout vec3 c, sampler2D s, vec4 at, vec2 how) {
    vec2 u = (px - at.xy) / at.zw;
    if (how.x <= 0 || u != clamp(u, 0, 1)) return;
    vec4 t = vec4(0);
    if (how.y < .05) t = textureLod(s, u, 0);
    else for (int i = 0; i < 9; i++) t += textureLod(s, u + vec2(i % 3 - 1, i / 3 - 1) * how.y * form.w / at.zw, how.y * .5) / 9;
    c = c * (1 - t.a * how.x) + t.rgb * how.x;
}
void main() {
    float s = form.w, d = field(px);
    vec2 g = vec2(field(px + vec2(.7, 0)) - field(px - vec2(.7, 0)), field(px + vec2(0, .7)) - field(px - vec2(0, .7))) / 1.4;
    vec2 n = g / max(length(g), .001);
    float cover = clamp(.5 - d, 0, 1);
    float low = max(plain(px - vec2(0, 5 * s)), 0) / s, near = max(plain(px), 0) / s;       // the edge above throws no shadow
    float shade = look.z * (.30 * exp(-low * low / 110) + .16 * exp(-near / 1.3)) * smoothstep(30, 20, low);
    shade += (fract(52.9829189 * fract(dot(px, vec2(.06711056, .00583715)))) - .5) / 255 * step(.004, shade);
    if (cover <= 0) { color = vec4(0, 0, 0, max(shade, 0) * look.w); return; }

    float up = max(dot(n, SUN), 0), down = max(-dot(n, SUN), 0), line = smoothstep(1.5, .4, abs(d + .9));
    float edge = form.z > .01 ? smoothstep(1., 9. * s, px.y) : 1.;         // no rim where it grows out of the screen's edge
    vec3 ink = vec3(.028, .029, .033) + .022 * smoothstep(body.y + body.w, body.y - body.w, px.y);
    ink += line * edge * (.07 + .13 * up);
    vec3 c = ink;
    if (look.x > 0) {
        float bevel = min(body.w, 15 * s), e = 1 - clamp(-d / bevel, 0, 1);
        vec3 b = vec3(0);
        vec2 q = px - n * bevel * .9 * e * e * sqrt(e);
        for (int i = 0; i < 16; i++) {
            float a = i * 2.39996, r = sqrt((i + .5) / 16) * 6.5 * s;
            b += behind(q + r * vec2(cos(a), sin(a))) / 16;
        }
        float l = dot(b, vec3(.3, .59, .11));
        b = mix(vec3(l), b, 1.45);
        b = mix(veil.rgb, mix(b, veil.rgb, veil.a), look.y);
        float light = line * edge * (.28 + .62 * up * up + .40 * down * down) + .16 * pow(e, 3.) * up + .07 * pow(e, 3.) * down;
        b += (1 - b) * clamp(light, 0, 1);
        c = mix(ink, clamp(b, 0, 1), look.x);
    }
    lay(c, old, po, show.zw);
    lay(c, new, pn, show.xy);
    if (dotc.a > 0) {
        float r = length(px - dot1.xy) - dot1.z;
        c = mix(c, dotc.rgb, dotc.a * clamp(.5 - r, 0, 1) * (dot1.w < 0 ? clamp(r + 1.5 * s + .5, 0, 1) : 1.));      // below 0: only a ring
        c += dotc.rgb * dotc.a * max(dot1.w, 0) * .38 * exp(-max(r, 0) * max(r, 0) / (9 * s * s)) * step(0, r);
    }
    if (twoc.a > 0) {
        float r = melt(length(px - two.xy - vec2(two.z, 0)) - two.w, length(px - two.xy + vec2(two.z, 0)) - two.w, two.w * 1.5);
        c = mix(c, twoc.rgb, twoc.a * clamp(.5 - r, 0, 1));
    }
    color = vec4(clamp(c, 0, 1) * cover, cover + max(shade, 0) * (1 - cover)) * look.w;
}"""


@dataclass
class Look:
    """One picture of the bar."""
    x: float
    y: float
    w: float
    h: float
    radius: float
    square: float = 2.0
    hang: float = 0.0
    glass: float = 0.0
    shadow: float = 1.0
    alpha: float = 1.0
    veil: tuple = (.1, .12, .14, .5)
    new: tuple = ("", 1.0, 0.0, 1.0)        # which words, strength, blur, size
    old: tuple = ("", 0.0, 0.0, 1.0)
    dot: tuple = (0.0, 0.0, 0.0, 0.0)       # middle, radius, glow; glow -1: a hollow ring
    dot_color: tuple = (1, 1, 1, 0)
    two: tuple = (0.0, 0.0, 0.0, 0.0)
    two_color: tuple = (1, 1, 1, 0)
    shift: tuple = field(default=(0.0, 0.0))        # words moved off the middle


class Skin:
    def __init__(self, w, h, scale):
        self.g, self.scale, self.w, self.h = glass.Glass(None, (w, h)), scale, w, h
        self.g._sheet("last")
        self.p = self.g.programs["bar"] = glass.Program(self.g.gl, "bar", BODY)
        gl = self.g.gl
        gl.UseProgram(self.p.id)
        for i, n in enumerate(("new", "old", "back")):
            gl.Uniform1i(self.p[n], i)
        self.words, self.back, self.number = {}, None, 0

    def write(self, name, im):
        """Words under a name; they stay until forgotten."""
        self.g.picture(name, im)
        gl = self.g.gl
        gl.BindTexture(glass.TEX, self.g.tex[name][0])
        gl.TexParameteri(glass.TEX, 0x2801, 0x2703)
        gl.GenerateMipmap(glass.TEX)
        self.words[name] = im.size

    def forget(self, keep=()):
        for n in [n for n in self.words if n not in keep]:
            del self.words[n]
            self.g._here().DeleteTextures(1, byref(ctypes.c_uint(self.g.tex.pop(n)[0])))

    def backdrop(self, number, area, points):
        """What lies behind: lowest line first, one number for a point, as Windows gives it."""
        if number == self.number:
            return
        gl, (l, t, w, h) = self.g._here(), area
        if self.back is None:
            self.back = self.g._texture(), None
            gl.TexParameteri(glass.TEX, 0x2801, 0x2703)
        gl.BindTexture(glass.TEX, self.back[0])
        points = np.ascontiguousarray(points)
        gl.TexImage2D(glass.TEX, 0, 0x8058, w, h, 0, 0x80E1, 0x1401, points.ctypes.data)
        gl.GenerateMipmap(glass.TEX)
        self.back, self.number = (self.back[0], area), number

    def draw(self, k, into, row):
        """Look k into memory at address `into`, `row` points a line, lowest line first."""
        gl, p, s = self.g._here(), self.p, self.scale
        gl.BindFramebuffer(glass.BUFFER, self.g.sheets["last"][0])
        gl.Viewport(0, 0, self.w, self.h)
        gl.Disable(0x0BE2)
        gl.UseProgram(p.id)
        known = self.back is not None and self.back[1] is not None
        gl.Uniform2f(p["size"], self.w, self.h)
        gl.Uniform4f(p["leaf"], 0, 0, 1, 0)
        gl.Uniform4f(p["box"], 0, 0, self.w, self.h)
        gl.Uniform4f(p["body"], k.x, k.y, k.w / 2, k.h / 2)
        gl.Uniform4f(p["form"], min(k.radius, k.w / 2, k.h / 2), k.square, k.hang, s)
        gl.Uniform4f(p["look"], k.glass, 1 if known else 0, k.shadow, k.alpha)
        gl.Uniform4f(p["veil"], *k.veil)
        gl.Uniform4f(p["from"], *(self.back[1] if known else (0, 0, 1, 1)))
        for unit, (name, _, _, size), place in ((0, k.new, "pn"), (1, k.old, "po")):
            gl.ActiveTexture(0x84C0 + unit)
            if name in self.words:
                w, h = (v * size for v in self.words[name])
                l, t = k.x + k.shift[0] - w / 2, k.y + k.shift[1] - h / 2
                if size == 1:                           # on whole pixels: sharp
                    l, t = math.floor(l + .5), math.floor(t + .5)
                gl.BindTexture(glass.TEX, self.g.tex[name][0])
                gl.Uniform4f(p[place], l, t, w, h)
            else:
                gl.Uniform4f(p[place], 0, 0, 1, 1)
        gl.ActiveTexture(0x84C2)
        gl.BindTexture(glass.TEX, self.back[0] if known else 0)
        gl.ActiveTexture(0x84C0)
        gl.Uniform4f(p["show"], k.new[1] if k.new[0] in self.words else 0, k.new[2], k.old[1] if k.old[0] in self.words else 0, k.old[2])
        for name, v in (("dot1", k.dot), ("dotc", k.dot_color), ("two", k.two), ("twoc", k.two_color)):
            gl.Uniform4f(p[name], *v)
        gl.DrawArrays(5, 0, 4)
        gl.PixelStorei(0x0D02, row)
        gl.ReadPixels(0, 0, self.w, self.h, 0x80E1, 0x1401, into)
        gl.PixelStorei(0x0D02, 0)

    def picture(self, k):
        """-> RGBA with straight alpha, upper line first (tests, previews)."""
        a = np.empty((self.h, self.w, 4), np.uint8)
        self.draw(k, a.ctypes.data, self.w)
        a = a[::-1, :, [2, 1, 0, 3]].astype(float)
        a[..., :3] = np.minimum(255, a[..., :3] * 255 / np.maximum(a[..., 3:], 1))
        return a.astype(np.uint8)

    def close(self):
        if self.g:
            if self.back:
                self.g._here().DeleteTextures(1, byref(ctypes.c_uint(self.back[0])))
            self.g.close()
        self.g = self.back = None
