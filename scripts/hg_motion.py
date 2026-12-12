"""beUI motion tokens and a single, idle-free Qt clock for all workspaces."""
from __future__ import annotations

import math
import sys
from time import perf_counter
from weakref import WeakKeyDictionary

from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import QApplication
from shiboken6 import isValid

PRESS = (500, 30, .6)
SWAP = (460, 30, .55)
PANEL = (420, 40, .5)
LAYOUT = (360, 32, .6)
MOUSE = (200, 15, .3)
GLIDE = (700, 50, .5)
OUT = (.16, 1, .3, 1)
IN = (.55, 0, 1, .45)
IN_OUT = (.77, 0, .175, 1)
DRAWER = (.32, .72, 0, 1)


def duration_spring(ms, bounce):
    # Motion's zero-velocity envelope, solved for an amplitude of 0.001 at duration.
    z = min(1, max(.05, 1 - bounce))
    t = ms / 1000
    if z == 1:
        lo, hi = 0., 30.
        for _ in range(48):
            x = (lo + hi) / 2
            if (1 + x) * math.exp(-x) > .001:
                lo = x
            else:
                hi = x
        w = hi / t
    else:
        w = -math.log(.001 * math.sqrt(1 - z*z)) / (z*t)
    return (w*w, 2*z*w, 1.)


MORPH = duration_spring(500, .22)


def spring(spec, t, start, target, velocity=0.):
    """Displacement and velocity in units and units/s, independent of repaint cadence."""
    k, c, m = spec
    a = c / (2*m)
    d = a*a - k/m
    x = start - target
    v = velocity + a*x
    if d > 1e-8:
        b = math.sqrt(d)
        l, r = -a + b, -a - b
        p = .5 * (x + v/b) * math.exp(l*t)
        q = .5 * (x - v/b) * math.exp(r*t)
        return target + p + q, l*p + r*q
    if d < -1e-8:
        b = math.sqrt(-d)
        co, si = math.cos(b*t), math.sin(b*t)
        y, dy = x*co + v*si/b, v*co - b*x*si
    else:
        y, dy = x + v*t, v
    amp = math.exp(-a*t)
    return target + amp*y, amp*(dy-a*y)


def bezier(curve, x):
    if x <= 0 or x >= 1:
        return min(1., max(0., x))
    def point(a, b, p):
        return 3*p*(1-p)*((1-p)*a+p*b)+p**3
    lo, hi = 0., 1.
    for _ in range(18):
        p = (lo+hi)/2
        if point(curve[0], curve[2], p) < x:
            lo = p
        else:
            hi = p
    return point(curve[1], curve[3], p)


def reduce_motion():
    app = QApplication.instance()
    override = app.property("reduceMotion")
    if override is not None:
        return bool(override)
    if sys.platform == "win32":
        import ctypes
        enabled = ctypes.c_int(1)
        ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(enabled), 0)
        return not enabled.value
    return False


class Clock:
    def __init__(self):
        self.tracks = WeakKeyDictionary()
        self.timer = QTimer(QApplication.instance())
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.setInterval(16)
        self.timer.timeout.connect(self.tick)

    def animate(self, widget, key, end, spec=LAYOUT, *, ms=0, delay=0, loop=False):
        start = getattr(widget, key)
        tracks = self.tracks.setdefault(widget, {})
        old = tracks.get(key)
        if old and old[1] == end and old[3] == spec and old[6] == loop:
            return
        velocity = tracks.pop(key)[2] if old else 0.
        if ((not ms and len(spec) == 4) or not widget.isVisible() or widget.window().isMinimized() or reduce_motion()
                or (start == end and not loop and abs(velocity) < .01)):
            self.apply(widget, key, 0. if loop else end)
            return
        tracks[key] = [start, end, velocity, spec, perf_counter()+delay/1000, ms/1000, loop]
        if not self.timer.isActive():
            self.timer.start()

    def apply(self, widget, key, value):
        setattr(widget, key, value)
        hook = getattr(widget, "motion_changed", None)
        if hook:
            hook(key, value)
        else:
            widget.update()

    def tick(self):
        now = perf_counter()
        for widget, tracks in list(self.tracks.items()):
            if not isValid(widget):
                self.tracks.pop(widget, None)
                continue
            hidden = not widget.isVisible() or widget.window().isMinimized()
            for key, track in list(tracks.items()):
                start, end, v, spec, then, duration, loop = track
                elapsed = now - then
                if hidden:
                    value, done = (0. if loop else end), True
                elif elapsed < 0:
                    continue
                elif loop:
                    value, done = (elapsed % duration) / duration, False
                elif duration:
                    value = start + (end-start)*bezier(spec, elapsed/duration)
                    done = elapsed >= duration
                else:
                    value, velocity = spring(spec, elapsed, start, end, v)
                    done = (elapsed >= .5 if spec == MORPH else
                            (abs(end-value) < .0005 and abs(velocity) < .01) or elapsed > 2.)
                    if not done and spec != MORPH:
                        track[0], track[2], track[4] = value, velocity, now
                if done:
                    tracks.pop(key, None)
                    if not loop:
                        value = end
                self.apply(widget, key, value)
            if not tracks:
                self.tracks.pop(widget, None)
        if not self.tracks:
            self.timer.stop()


def clock():
    app = QApplication.instance()
    if not hasattr(app, "_beui_clock"):
        app._beui_clock = Clock()
    return app._beui_clock


def animate(*args, **kwargs):
    clock().animate(*args, **kwargs)
