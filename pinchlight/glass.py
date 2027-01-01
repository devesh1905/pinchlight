"""A glass cursor and the small OpenGL layer it needs. Only ctypes: opengl32, gdi32, user32.

  g = Glass(frame.winfo_id(), (w, h))        draws into that window; Glass(None, (w, h)) draws unseen, for tests
  g.picture("home", pil_image)
  f = Follow(72)                             the motion, one for each cursor
  g.frame([("home", x, y, 1, 1)], [f(target, t, press)], back=(223, 227, 231), t=t)

All places are window pixels, x to the right, y down. Colours are 0..255. One Glass belongs to one thread.
"""
import ctypes
import math
from ctypes import POINTER, c_char_p, c_float, c_int, c_ssize_t, c_ubyte, c_uint, c_void_p
from dataclasses import dataclass

import numpy as np
from PIL import Image


@dataclass
class Shape:
    """One cursor. (x, y) is its middle. press only lights the rim: Follow has already made w and h smaller.
    pull: direction and amount of the stretch while it flies, (0.1, 0) = a tenth longer to the side."""
    x: float
    y: float
    w: float
    h: float
    radius: float
    press: float = 0.0
    strength: float = 1.0
    tint: tuple = (255, 255, 255, 0.0)      # the last is how much, 0..1
    pull: tuple = (0.0, 0.0)


# ---------- motion ----------

def spring(x, v, goal, w, dt, damp=1.0):
    """The exact path of a spring after dt, so the frame rate does not matter. -> x, v"""
    a = x - goal
    if damp >= 1:
        b, e = v + w * a, math.exp(-w * dt)
        return goal + (a + b * dt) * e, (v - w * b * dt) * e
    q, e = w * math.sqrt(1 - damp * damp), math.exp(-damp * w * dt)
    c, si, co = (v + damp * w * a) / q, math.sin(q * dt), math.cos(q * dt)
    return goal + e * (a * co + c * si), e * ((c * q - damp * w * a) * co - (a * q + damp * w * c) * si)


def ease(x):
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


class Follow:
    """Where the glass is now. The target is a point (x, y) or (x, y, size), a button (left, top, right, bottom, radius), or None to fade out."""
    GROW = 6            # px round a button
    QUICK, CALM = 42, 13    # spring speeds: on its way, and resting on a trembling point
    STEP = .004
    SQUEEZE, MOST = .08, 16     # a press makes it this much smaller, but never by more px than this

    def __init__(self, size=72):
        self.size, self.t, self.kind = size, None, None
        self.at = [[0.0, 0.0] for _ in range(6)]                # value and speed of x, y, w, h, radius, and how free it is
        self.press, self.strength = [0.0, 0.0], [0.0, 0.0]
        self.goal, self.speed = None, (0.0, 0.0)

    def _want(self, target):
        """-> kind, [x, y, w, h, radius, free]"""
        v = None if target is None else [float(a) for a in target]
        if not v or not all(map(math.isfinite, v)):
            return None, None
        if len(v) < 4:
            x, y, size = (*v, self.size)[:3]
            return "point", [x, y, size, size, size / 2, 1.0]
        l, t, r, b, radius, g = *v, self.GROW
        return "thing", [(l + r) / 2, (t + b) / 2, r - l + 2 * g, b - t + 2 * g, radius + g, 0.0]

    def __call__(self, target, t, press=False):
        kind, want = self._want(target)
        dt = 0.0 if self.t is None else max(0.0, t - self.t)
        self.t = t if self.t is None else max(t, self.t)
        if want and (self.strength[0] < .02 or dt > .5):        # not there before, or long ago: start at the place
            small = 1 if self.strength[0] > .02 else .7
            grow = small if kind == "point" else 1
            self.at = [[a, 0.0] for a in (want[0], want[1], want[2] * grow, want[3] * grow, want[4] * grow, want[5])]
            self.speed, self.goal = (0.0, 0.0), None
        if kind == "point" and self.kind == "point" and self.goal and dt > 0:
            d = [(want[i] - self.goal[i]) / dt for i in (0, 1)]
            if math.hypot(*d) > 6000:                           # a jump, not a movement
                d = 0.0, 0.0
            k = 1 - math.exp(-dt / .05)
            self.speed = tuple(s + k * (a - s) for s, a in zip(self.speed, d))
        elif kind != "point":
            self.speed = 0.0, 0.0
        self.kind, self.goal = kind, want or self.goal
        left = min(dt, .5)
        while left > 1e-9:
            self._step(min(left, self.STEP), kind, press)
            left -= self.STEP
        return self.shape()

    def _step(self, dt, kind, press):
        if self.goal:
            g, lead, w = list(self.goal), (0.0, 0.0), self.QUICK
            if kind == "point":
                far = math.hypot(g[0] - self.at[0][0], g[1] - self.at[1][0])
                k = ease((far - 2) / 16)
                w = self.CALM + (self.QUICK - self.CALM) * k
                m = 1.3 * k / w * min(1, 900 / (1 + math.hypot(*self.speed)))       # looks a little ahead, so a steady movement has no lag
                g[0], g[1] = g[0] + self.speed[0] * m, g[1] + self.speed[1] * m
            for i, a in enumerate(self.at):
                a[:] = spring(*a, g[i], w if i < 2 else self.QUICK, dt)
        self.press[:] = spring(*self.press, 1.0 if press else 0.0, 48, dt, .9 if press else .42)
        self.strength[:] = spring(*self.strength, 1.0 if kind else 0.0, 34, dt)

    def shape(self):
        (x, vx), (y, vy), (w, _), (h, _), (r, _), (free, _) = self.at
        p, s = self.press[0], min(1.0, max(0.0, self.strength[0]))
        w, h = (max(1.0, a - p * min(self.SQUEEZE * a, self.MOST)) for a in (w, h))
        fast = math.hypot(vx, vy)
        pull = .2 * ease(fast / 3500) * max(0.0, min(1.0, free)) ** 3 / max(fast, 1e-6)
        return Shape(x, y, w, h, min(max(r, 1.0), w / 2, h / 2), min(1.0, max(0.0, p)), 0.0 if s < .004 else s, pull=(vx * pull, vy * pull))


# ---------- shaders ----------

QUAD = """#version 330 core
uniform vec4 box;      // left, top, right, bottom in window pixels
uniform vec2 size;
uniform vec4 leaf;     // a book page turning about its left edge: that edge, its middle height, width, angle. 0: none
out vec2 at, px;
void main() {
    at = vec2(gl_VertexID & 1, gl_VertexID >> 1);
    px = mix(box.xy, box.zw, at);
    if (leaf.w > 0) {
        float u = px.x - leaf.x;
        px = vec2(leaf.x + u * cos(leaf.w), leaf.y + (px.y - leaf.y) * (1 + .16 * u / leaf.z * sin(leaf.w)));
    }
    gl_Position = vec4(px.x / size.x * 2 - 1, 1 - px.y / size.y * 2, 0, 1);
}"""

SPRITE = """#version 330 core
in vec2 at, px; out vec4 color;
uniform sampler2D img; uniform float alpha; uniform vec4 leaf;
void main() {
    color = texture(img, at) * alpha;
    if (leaf.w > 0) { vec2 e = min(at, 1 - at) / fwidth(at); color *= clamp(min(e.x, e.y), 0, 1); }      // slanting edges stay smooth
}"""

GLOW = """#version 330 core
in vec2 at, px; out vec4 color;
uniform vec4 what;     // middle, half size
uniform float radius, soft; uniform vec4 light;
void main() {
    vec2 q = abs(px - what.xy) - what.zw + radius;
    float d = length(max(q, 0)) + min(max(q.x, q.y), 0) - radius;
    float a = d > 0 ? .62 * exp(-d * d / (soft * soft)) + .38 * exp(-3 * d / soft) : exp(-d * d / 12);
    a *= smoothstep(2.6 * soft, 1.6 * soft, d);
    a += (fract(52.9829189 * fract(dot(px, vec2(.06711056, .00583715)))) - .5) / 255;     // no steps in the soft part
    a = clamp(a * light.a, 0, 1);
    color = vec4(light.rgb * a, a);
}"""

LENS = """#version 330 core
in vec2 at, px; out vec4 color;
uniform sampler2D scene; uniform vec2 size;
uniform int n; uniform float melt, free;     // free: 1 a circle, 0 a frame round a button
uniform vec4 body[2], more[2], tint[2];     // middle + half size; radius, press, strength, bevel
uniform vec2 pull[2];
uniform int over; uniform float seen; uniform vec4 from;    // over.py: glass on nothing, for a clear window. How much of the screen is seen; where `scene` is
const vec2 SUN = vec2(-.6, -.8);

float one(int i, vec2 p) {
    p -= body[i].xy;
    float s = length(pull[i]);
    if (s > .0005) {
        vec2 dir = pull[i] / s, along = dir * dot(p, dir);
        p = along / (1 + s) + (p - along) * sqrt(1 + s);
    }
    vec2 q = abs(p) - body[i].zw + more[i].x;
    return length(max(q, 0)) + min(max(q.x, q.y), 0) - more[i].x;
}
float field(vec2 p) {
    float a = one(0, p);
    if (n < 2) return a;
    float b = one(1, p), h = max(melt - abs(a - b), 0) / melt;
    return min(a, b) - h * h * melt * .25;      // two drops run together
}
vec3 back(vec2 p) {
    if (over == 1) { p = (p - from.xy) / from.zw; return texture(scene, vec2(p.x, 1 - p.y)).rgb; }
    return texture(scene, vec2(p.x, size.y - p.y) / size).rgb;
}

void main() {
    float share = n < 2 ? 0. : smoothstep(-melt, melt, one(0, px) - one(1, px));
    vec4 m = mix(more[0], more[1], share), t4 = mix(tint[0], tint[1], share);
    float press = m.y, bevel = m.w;
    vec2 g = vec2(field(px + vec2(.7, 0)) - field(px - vec2(.7, 0)), field(px + vec2(0, .7)) - field(px - vec2(0, .7))) / 1.4;
    float deep = field(px), d = deep / clamp(length(g), .7, 1.4);
    vec2 out2 = g / max(length(g), 1.);         // the way out; short in the neck between two drops, where it turns round
    float cover = clamp(.5 - d, 0, 1);

    float under = field(px - vec2(0, .16 * bevel + 2.));
    float shade = .17 * exp(-max(under, 0) * max(under, 0) / 90.) + .20 * exp(-max(d, 0) / 1.6);
    shade *= smoothstep(26., 12., under) * (1 - .7 * t4.a) * (.72 + .28 * free);
    if (cover <= 0) { color = vec4(0, 0, 0, shade * m.z); return; }

    float e = 1 - clamp(-deep / bevel, 0, 1);      // 1 at the rim, 0 where the glass is flat
    float bend = (mix(.28, .95, free) + .15 * press) * bevel * e * e * sqrt(e);
    vec2 side = vec2(-out2.y, out2.x) * 1.5 * e;
    vec3 c = vec3(0);
    const vec3 split[5] = vec3[5](vec3(.5, 0, 0), vec3(.35, .25, 0), vec3(.15, .5, .15), vec3(0, .25, .35), vec3(0, 0, .5));
    for (int i = 0; i < 5; i++) {               // each colour bends a little differently; the taps also make the frost
        float k = float(i - 2) * .5;
        vec2 p = px - out2 * bend * (1 + mix(.2, .08, free) * k);
        c += split[i] * .5 * (back(p + side * (1 - abs(k))) + back(p - side * (1 - abs(k))));
    }
    vec3 bent = c;
    float sun = dot(out2, SUN), up = max(sun, 0), down = max(-sun, 0);
    float veil = .012 + .10 * e * e * free, thick = 1 - mix(.13 * e * e, .10 * e * e * e, free) - e * e * e * .14 * down;
    c = mix(c, vec3(1), veil);
    c *= thick;    // thick glass takes a little light: this is what shows on a white page
    float line = smoothstep(1.7, .5, abs(d + 1.3));
    float bright = .20 + .75 * up * up + .55 * pow(down, 4.) + .35 * press;
    float sheen = pow(e, 1.5) * smoothstep(0., .25, 1 - e) * (.34 * pow(up, 3.) + .14 * pow(down, 5.) + .10 * press);
    float dye = t4.a * (.06 + .94 * e * e), light = clamp(line * bright + sheen, 0, 1), edge = 1 - .22 * smoothstep(-1.1, .3, d) * (1 - .5 * up);
    c = mix(c, t4.rgb, dye);
    c = c + (1 - c) * light;
    c *= edge;
    if (over == 1) {                            // only what is really bent is painted; the real screen shows through the rest, sharp and never late
        vec2 q = abs((px - from.xy) / from.zw - .5) * from.zw;
        float o = seen * smoothstep(.2, 1.2, bend) * (1 - smoothstep(-4., 0., max(q.x - from.z * .5, q.y - from.w * .5)));
        float keep = (1 - veil) * thick * (1 - dye) * (1 - light) * edge;
        color = vec4((c - bent * keep * (1 - o)) * cover, (1 - keep * (1 - o)) * cover + shade * (1 - cover)) * m.z;
        return;
    }
    color = vec4(c * cover, cover + shade * (1 - cover)) * m.z;
}"""


# ---------- OpenGL by hand ----------

class Format(ctypes.Structure):
    """PIXELFORMATDESCRIPTOR"""
    _fields_ = ([("size", ctypes.c_ushort), ("version", ctypes.c_ushort), ("flags", c_uint), ("type", c_ubyte), ("bits", c_ubyte)]
                + [(f"b{i}", c_ubyte) for i in range(17)] + [(f"m{i}", c_uint) for i in range(3)])


def _dll(name, table):
    d = ctypes.WinDLL(name, use_last_error=True)        # our own copy: the argument types of other modules stay as they are
    for f, (res, *args) in table.items():
        getattr(d, f).restype, getattr(d, f).argtypes = res, args
    return d


P, I, U, F, Z = c_void_p, c_int, c_uint, c_float, c_ssize_t
user = _dll("user32", dict(GetDC=(P, P), ReleaseDC=(I, P, P), DestroyWindow=(I, P), IsWindow=(I, P),
                           CreateWindowExW=(P, U, ctypes.c_wchar_p, ctypes.c_wchar_p, U, I, I, I, I, P, P, P, P)))
gdi = _dll("gdi32", dict(ChoosePixelFormat=(I, P, POINTER(Format)), SetPixelFormat=(I, P, I, POINTER(Format)), GetPixelFormat=(I, P), SwapBuffers=(I, P)))
wgl = _dll("opengl32", dict(wglCreateContext=(P, P), wglMakeCurrent=(I, P, P), wglDeleteContext=(I, P), wglGetProcAddress=(P, c_char_p),
                            wglGetCurrentContext=(P,)))

CALLS = dict(
    ActiveTexture=(None, U), GenerateMipmap=(None, U), GetString=(c_char_p, U), GetError=(U,), GetIntegerv=(None, U, P), Viewport=(None, I, I, I, I), ClearColor=(None, F, F, F, F), Clear=(None, U),
    Enable=(None, U), Disable=(None, U), BlendFunc=(None, U, U), DrawArrays=(None, U, I, I), Finish=(None,), Flush=(None,), PixelStorei=(None, U, I),
    ReadPixels=(None, I, I, I, I, U, U, P), GenTextures=(None, I, P), DeleteTextures=(None, I, P), BindTexture=(None, U, U), TexParameteri=(None, U, U, I),
    TexImage2D=(None, U, I, I, I, I, I, U, U, P), TexSubImage2D=(None, U, I, I, I, I, I, U, U, P),
    CreateShader=(U, U), ShaderSource=(None, U, I, POINTER(c_char_p), P), CompileShader=(None, U), GetShaderiv=(None, U, U, P),
    GetShaderInfoLog=(None, U, I, P, P), DeleteShader=(None, U), CreateProgram=(U,), AttachShader=(None, U, U), LinkProgram=(None, U),
    GetProgramiv=(None, U, U, P), GetProgramInfoLog=(None, U, I, P, P), DeleteProgram=(None, U), UseProgram=(None, U), GetUniformLocation=(I, U, c_char_p),
    Uniform1i=(None, I, I), Uniform1f=(None, I, F), Uniform2f=(None, I, F, F), Uniform4f=(None, I, F, F, F, F), Uniform2fv=(None, I, I, P), Uniform4fv=(None, I, I, P),
    GenVertexArrays=(None, I, P), BindVertexArray=(None, U), DeleteVertexArrays=(None, I, P), GenFramebuffers=(None, I, P), DeleteFramebuffers=(None, I, P),
    BindFramebuffer=(None, U, U), FramebufferTexture2D=(None, U, U, U, U, I), CheckFramebufferStatus=(U, U), BlitFramebuffer=(None, I, I, I, I, I, I, I, I, U, U))
TEX, READ, DRAW, BUFFER = 0x0DE1, 0x8CA8, 0x8CA9, 0x8D40


class GL:
    """The OpenGL functions of one context, without their first two letters."""

    def __init__(self):
        for name, sig in CALLS.items():
            setattr(self, name, self.get("gl" + name, *sig))

    @staticmethod
    def get(name, res, *args):
        a = wgl.wglGetProcAddress(name.encode())
        if a and a not in (1, 2, 3, 2 ** 64 - 1):
            return ctypes.WINFUNCTYPE(res, *args)(a)
        f = getattr(wgl, name, None)                    # the old ones live in the dll itself
        if f is None:
            raise RuntimeError(f"OpenGL 3.3 is missing: no {name}")
        f.restype, f.argtypes = res, args
        return f


class Program:
    def __init__(self, gl, name, source):
        self.gl, self.id, self.places, parts = gl, gl.CreateProgram(), {}, []
        ok, log = c_int(), ctypes.create_string_buffer(4096)
        for kind, text in ((0x8B31, QUAD), (0x8B30, source)):
            s = gl.CreateShader(kind)
            gl.ShaderSource(s, 1, (c_char_p * 1)(text.encode()), None)
            gl.CompileShader(s)
            gl.GetShaderiv(s, 0x8B81, ctypes.byref(ok))
            if not ok.value:
                gl.GetShaderInfoLog(s, 4096, None, log)
                raise RuntimeError(f"the {name} shader does not compile:\n{log.value.decode(errors='replace')}")
            gl.AttachShader(self.id, s)
            parts.append(s)
        gl.LinkProgram(self.id)
        gl.GetProgramiv(self.id, 0x8B82, ctypes.byref(ok))
        if not ok.value:
            gl.GetProgramInfoLog(self.id, 4096, None, log)
            raise RuntimeError(f"the {name} shader does not link:\n{log.value.decode(errors='replace')}")
        for s in parts:
            gl.DeleteShader(s)

    def __getitem__(self, name):
        if name not in self.places:
            self.places[name] = self.gl.GetUniformLocation(self.id, name.encode())
        return self.places[name]


class Glass:
    """Pictures, lights and up to two glass cursors, drawn into one window."""
    SOFT = 17           # px, how far a glow reaches
    EDGE = 34           # px of shadow round the glass that must be drawn too

    def __init__(self, hwnd=None, size=(1280, 800)):
        self.own, self.rc, self.dc, self.gl = hwnd is None, None, None, None
        self.tex, self.programs, self.vao = {}, {}, c_uint()
        self.sheets = {}                                # "scene" and "last": (framebuffer, texture)
        self.drawn, self.shown, self.renderer = None, None, ""
        self.hwnd = hwnd if hwnd is not None else user.CreateWindowExW(0x08000080, "STATIC", "glass", 0x80000000, 0, 0, 8, 8, None, None, None, None)
        try:
            self._context()
            self.gl = gl = GL()
            for name, source in dict(sprite=SPRITE, glow=GLOW, lens=LENS).items():
                self.programs[name] = Program(gl, name, source)
            gl.GenVertexArrays(1, ctypes.byref(self.vao))
            gl.BindVertexArray(self.vao)
            gl.PixelStorei(0x0CF5, 1)
            gl.PixelStorei(0x0D05, 1)
            gl.BlendFunc(1, 0x0303)                     # colours are already multiplied by their alpha
            gl.Disable(0x0BD0)                          # no dithering
            self.resize(*size)
        except Exception:
            self.close()
            raise

    def _context(self):
        self.dc = user.GetDC(self.hwnd) if self.hwnd else None
        if not self.dc:
            raise RuntimeError("OpenGL: there is no such window")
        f = Format(size=ctypes.sizeof(Format), version=1, flags=0x4 | 0x20 | 0x1, bits=32)
        if not gdi.GetPixelFormat(self.dc):             # can be set only once in a window's life
            n = gdi.ChoosePixelFormat(self.dc, ctypes.byref(f))
            if not n or not gdi.SetPixelFormat(self.dc, n, ctypes.byref(f)):
                raise RuntimeError(f"OpenGL: this window takes no pixel format (error {ctypes.get_last_error()})")
        first = wgl.wglCreateContext(self.dc)
        if not first or not wgl.wglMakeCurrent(self.dc, first):
            if first:
                wgl.wglDeleteContext(first)
            raise RuntimeError(f"OpenGL does not start here (error {ctypes.get_last_error()})")
        self.rc = first
        make = wgl.wglGetProcAddress(b"wglCreateContextAttribsARB")
        if make:
            want = (c_int * 7)(0x2091, 3, 0x2092, 3, 0x9126, 1, 0)      # 3.3, core
            rc = ctypes.WINFUNCTYPE(P, P, P, P)(make)(self.dc, None, want)
            if rc:
                wgl.wglMakeCurrent(self.dc, rc)
                wgl.wglDeleteContext(first)
                self.rc = rc
        text = lambda n: (GL.get("glGetString", c_char_p, U)(n) or b"").decode(errors="replace")
        version, self.renderer = text(0x1F02), text(0x1F01)
        if tuple(int(x) for x in (version.split() or ["0.0"])[0].split(".")[:2]) < (3, 3):
            raise RuntimeError(f"OpenGL 3.3 is missing: this is {version or 'unknown'} on {self.renderer or 'unknown'}")
        swap = wgl.wglGetProcAddress(b"wglSwapIntervalEXT")
        if swap:
            ctypes.WINFUNCTYPE(I, I)(swap)(1)

    def _here(self):
        if not self.rc:
            raise RuntimeError("this Glass is closed")
        if wgl.wglGetCurrentContext() != self.rc and not wgl.wglMakeCurrent(self.dc, self.rc):
            raise RuntimeError(f"OpenGL: the window is gone or another thread draws (error {ctypes.get_last_error()})")
        return self.gl

    # -- pictures --
    def _texture(self):
        t = c_uint()
        self.gl.GenTextures(1, ctypes.byref(t))
        self.gl.BindTexture(TEX, t.value)
        for k, v in ((0x2801, 0x2601), (0x2800, 0x2601), (0x2802, 0x812F), (0x2803, 0x812F)):       # linear, clamped to the edge
            self.gl.TexParameteri(TEX, k, v)
        return t.value

    def picture(self, name, im):
        """Upload or replace. The same size again only fills the same texture."""
        gl = self._here()
        if im.mode != "RGB":
            im = im.convert("RGBA").convert("RGBa")
        kind, data, old = 0x1907 if im.mode == "RGB" else 0x1908, im.tobytes(), self.tex.get(name)
        if old and old[1] == im.size:
            gl.BindTexture(TEX, old[0])
            gl.TexSubImage2D(TEX, 0, 0, 0, *im.size, kind, 0x1401, data)
        else:
            t = old[0] if old else self._texture()
            gl.BindTexture(TEX, t)
            gl.TexImage2D(TEX, 0, 0x8058, *im.size, 0, kind, 0x1401, data)
            self.tex[name] = t, im.size
        self.drawn = None

    def _sheet(self, name):
        """A framebuffer of the window's size."""
        gl, b = self.gl, c_uint()
        self._drop(name)
        t = self._texture()
        gl.TexImage2D(TEX, 0, 0x8058, self.w, self.h, 0, 0x1908, 0x1401, None)
        gl.GenFramebuffers(1, ctypes.byref(b))
        gl.BindFramebuffer(BUFFER, b.value)
        gl.FramebufferTexture2D(BUFFER, 0x8CE0, TEX, t, 0)
        self.sheets[name] = b.value, t
        if gl.CheckFramebufferStatus(BUFFER) != 0x8CD5:
            raise RuntimeError(f"OpenGL cannot draw into a picture of {self.w} x {self.h}")

    def _drop(self, name):
        if name in self.sheets:
            b, t = self.sheets.pop(name)
            self.gl.DeleteFramebuffers(1, ctypes.byref(c_uint(b)))
            self.gl.DeleteTextures(1, ctypes.byref(c_uint(t)))

    def resize(self, w, h):
        self._here()
        self.w, self.h, self.drawn = max(1, int(w)), max(1, int(h)), None
        self._drop("last")
        self._sheet("scene")
        for p in self.programs.values():
            self.gl.UseProgram(p.id)
            self.gl.Uniform2f(p["size"], self.w, self.h)

    # -- drawing --
    def frame(self, sprites, cursors=(), back=(223, 227, 231), t=0.0):
        """Draw everything and show it. Waits for the screen (7 ms at 144 Hz, 16 at 60) when it has a window. t is not used yet."""
        gl = self._here()
        self.shown = list(sprites), [c for c in cursors if c and c.strength > .004][:2], tuple(back)
        if self.own:
            if "last" not in self.sheets:
                self._sheet("last")
            self._compose(self.sheets["last"][0])
            gl.Flush()
        else:
            self._compose(0)
            gdi.SwapBuffers(self.dc)

    def _compose(self, into):
        gl, (sprites, cursors, back) = self.gl, self.shown
        gl.Viewport(0, 0, self.w, self.h)
        if self.drawn != (sprites, back):               # only the glass moved: the scene is still there
            self._scene(sprites, back)
            self.drawn = sprites, back
        gl.Disable(0x0BE2)
        gl.BindFramebuffer(READ, self.sheets["scene"][0])
        gl.BindFramebuffer(DRAW, into)
        gl.BlitFramebuffer(0, 0, self.w, self.h, 0, 0, self.w, self.h, 0x4000, 0x2600)
        gl.BindFramebuffer(BUFFER, into)
        gl.Enable(0x0BE2)
        if cursors:
            self._lens(cursors)

    def _scene(self, sprites, back):
        gl, now = self.gl, None
        gl.BindFramebuffer(BUFFER, self.sheets["scene"][0])
        gl.ClearColor(*(v / 255 for v in back[:3]), 1)
        gl.Clear(0x4000)
        gl.Enable(0x0BE2)
        for s in sprites:
            kind = "glow" if s[0] == "glow" and len(s) == 8 else "sprite"
            p = self.programs[kind]
            if now != kind:
                gl.UseProgram(p.id)
                now = kind
            if kind == "glow":
                _, x, y, w, h, radius, color, strong = s
                if strong <= 0:
                    continue
                m = 2.6 * self.SOFT
                gl.Uniform4f(p["box"], x - w / 2 - m, y - h / 2 - m, x + w / 2 + m, y + h / 2 + m)
                gl.Uniform4f(p["what"], x, y, w / 2, h / 2)
                gl.Uniform1f(p["radius"], min(radius, w / 2, h / 2))
                gl.Uniform1f(p["soft"], self.SOFT)
                gl.Uniform4f(p["light"], *(v / 255 for v in color[:3]), strong)
            else:
                name, x, y, scale, alpha, *leaf = s
                if alpha <= 0:
                    continue
                tex, (w, h) = self.tex[name]
                l, t = x - w * scale / 2, y - h * scale / 2
                if scale == 1:                          # on whole pixels, so that text stays sharp
                    l, t = math.floor(l + .5), math.floor(t + .5)
                gl.BindTexture(TEX, tex)
                gl.Uniform4f(p["box"], l, t, l + w * scale, t + h * scale)
                gl.Uniform1f(p["alpha"], alpha)
                gl.Uniform4f(p["leaf"], *(leaf[0] if leaf else (0, 0, 1, 0)))
            gl.DrawArrays(5, 0, 4)

    @staticmethod
    def _free(c):
        """1 for a circle, 0 for the outline of a button."""
        return max(0.0, 1 - 2.5 * abs(c.w - c.h) / max(c.w, c.h)) * ease((2 * c.radius / max(1, min(c.w, c.h)) - .7) / .3)

    def _groups(self, cursors):
        """Two circles close together are one body, all else is drawn one by one. -> groups, how much they melt"""
        groups, melt = [[c] for c in cursors], 0.0
        if len(cursors) == 2:
            a, b = cursors
            melt = .27 * (a.w + b.w) * self._free(a) * self._free(b) * min(a.strength, b.strength)
            if melt > .5 and math.hypot(a.x - b.x, a.y - b.y) < .65 * (a.w + b.w) + melt + self.EDGE:
                groups = [[a, b]]
        return groups, melt

    def _lens(self, cursors):
        """The glass."""
        gl, p = self.gl, self.programs["lens"]
        gl.UseProgram(p.id)
        gl.BindTexture(TEX, self.sheets["scene"][1])
        groups, melt = self._groups(cursors)
        for g in groups:
            self._body(p, g, melt)
            gl.DrawArrays(5, 0, 4)

    def _body(self, p, g, melt):
        """Tell the shader about one body."""
        gl = self.gl
        boxes, body, more, tint, pull = [], [], [], [], []
        for c in g:
            half, free = min(c.w, c.h) / 2, self._free(c)
            bevel = max(4, min(half, (1 - free) * min(15, max(8, c.radius), .5 * half) + free * .72 * half))
            x, y = (.6 * v + self.EDGE + melt / 4 + 4 for v in (c.w, c.h))
            boxes.append((c.x - x, c.y - y, c.x + x, c.y + y))
            body += c.x, c.y, c.w / 2, c.h / 2
            more += min(c.radius, half), c.press, c.strength, bevel
            tint += *(v / 255 for v in c.tint[:3]), c.tint[3]
            pull += c.pull
        box = [f(v) for f, v in zip((min, min, max, max), zip(*boxes))]
        gl.Uniform4f(p["box"], *box)
        gl.Uniform1i(p["n"], len(g))
        gl.Uniform1f(p["melt"], max(melt, .5))
        gl.Uniform1f(p["free"], sum(map(self._free, g)) / len(g))
        for name, v, call, k in (("body", body, gl.Uniform4fv, 4), ("more", more, gl.Uniform4fv, 4), ("tint", tint, gl.Uniform4fv, 4), ("pull", pull, gl.Uniform2fv, 2)):
            call(p[name], len(g), (c_float * (k * len(g)))(*v))

    def read(self):
        """The last frame as a picture."""
        gl = self._here()
        if not self.shown:
            raise RuntimeError("no frame has been drawn yet")
        if "last" not in self.sheets:
            self._sheet("last")
        self._compose(self.sheets["last"][0])           # what a window shows cannot be read back, so it is drawn again
        data = np.empty((self.h, self.w, 3), np.uint8)
        gl.ReadPixels(0, 0, self.w, self.h, 0x1907, 0x1401, data.ctypes.data)
        return Image.fromarray(data[::-1].copy())

    def close(self):
        """Frees everything. Safe to call twice, and after the window is gone."""
        rc, self.rc = self.rc, None
        if rc:
            if self.gl and wgl.wglMakeCurrent(self.dc, rc):
                for name in list(self.sheets):
                    self._drop(name)
                for t, _ in self.tex.values():
                    self.gl.DeleteTextures(1, ctypes.byref(c_uint(t)))
                for p in self.programs.values():
                    self.gl.DeleteProgram(p.id)
                self.gl.DeleteVertexArrays(1, ctypes.byref(self.vao))
            wgl.wglMakeCurrent(None, None)
            wgl.wglDeleteContext(rc)
        self.tex, self.programs, self.sheets = {}, {}, {}
        dc, self.dc = self.dc, None
        if dc:
            user.ReleaseDC(self.hwnd, dc)
        if self.own and self.hwnd:
            user.DestroyWindow(self.hwnd)
        self.hwnd = None
