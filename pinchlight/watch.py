"""The webcam in a thread of its own: each picture becomes numbers and is dropped. On only between start() and stop()."""
import threading
import time
from collections import deque

import numpy as np

from . import hands
from . import track

SIZES = (dict(video_size="1280x720", framerate="30", vcodec="mjpeg"), dict(video_size="1280x720", framerate="30"), dict(video_size="640x480", framerate="30"), {})


def opened(name):
    """The camera, in the best of the ways it can do. Most give 30 large pictures a second only as MJPEG."""
    import av
    for n, way in enumerate(SIZES):
        try:
            return av.open(f"video={name}", format="dshow", options={**way, "rtbufsize": "20M", "use_video_device_timestamps": "0"})
        except (av.error.FFmpegError, ValueError):
            if n == len(SIZES) - 1:
                raise


def fresh(packets, late=.5, clock=time.perf_counter, dropped=None):
    """Camera pictures with the moment they were taken -> (picture, time). When the laptop is busy they pile up
    and come late: a little late is fine, as each has its true time; much too late ones are skipped undecoded to catch up.
    Not sooner: holes in the hand's movement lose pinches (a tenth missing in short bursts lost four of ten)."""
    base = since = last = None                                 # base: camera time to our time, from the quickest arrival
    for p in packets:
        if p.pts is None:
            continue
        now, taken = clock(), float(p.pts * p.time_base)
        base = now - taken if base is None else min(base + .02 * (now - last), now - taken)      # its clock may run up to 2 % slow
        last = now
        if now - base - taken > late:
            since = now if since is None else since
            if now - since < 2:
                if dropped is not None:
                    dropped.append(now)
                continue
            base = now - taken                                 # two seconds of only old ones: the camera's clock jumped
        since = None
        for frame in p.decode():
            yield frame.to_image(), base + taken


class Lead:
    """Of up to two hands the one that is meant: the higher one. It stays the same while its fingers are closed."""

    def __init__(self):
        self.id = None

    def __call__(self, found):
        now = next((h for h in found if h["id"] == self.id), None)
        top = min(found, key=lambda h: h["at"][1], default=None)
        if now is None or (now["ratio"] > .45 and top["at"][1] < now["at"][1] - .6 * now["size"]):
            now = top
        self.id = now["id"] if now else self.id
        return now


class Watch:
    """gaze: an eye model called with (picture, face points) -> numbers put behind our own ones in each look, or None."""

    def __init__(self, face=True, hand=True, source=None, gaze=None, show=False):
        self.want_face, self.want_hand, self.source, self.gaze, self.show = face, hand, source, gaze, show
        self.looks = deque(maxlen=2700)       # (time, numbers, eye patch), at least 90 s: a whole comparison round
        self.on_hand = None                   # called with (ratio or None, time the picture was taken, hand and face places)
        self.on_hands = None                  # called with (all hands as in hands.py, the one that leads, time)
        self.no_eyes = False                  # leave face and eyes alone for now
        self.face_seen = self.hand_seen = 0.0
        self.part = None                                       # which part the error is from
        self.error, self.running, self.frames, self.eyes, self.kept_rate = None, False, 0, 0, None
        self._work, self.old = dict(eyes=0.0, hand=0.0), []     # old: pictures skipped because they came too late
        self.view = self.face_points = None   # newest small picture with hand points, and face points: only to be shown, never kept
        self._new, self._wait, self._stop, self._face = threading.Condition(), dict(hand=deque(maxlen=8), eyes=deque(maxlen=1)), False, None

    def start(self):
        self._stop, self.running, self.began = False, True, time.perf_counter()
        self.cpu0 = time.process_time()
        self._threads = [threading.Thread(target=f, daemon=True) for f, on in
                         ((self._read, True), (self._measure_eyes, self.want_face), (self._measure_hand, self.want_hand)) if on]
        for t in self._threads:
            t.start()

    @property
    def work(self):
        return sum(self._work.values())

    def stop(self):
        self._stop = True
        with self._new:
            self._new.notify_all()
        for t in self._threads:
            t.join(3)
        self._clear()
        self.running, self.view, self.face_points = False, None, None
        s = time.perf_counter() - self.began
        import os
        return dict(rate_kept=self.kept_rate, seconds=round(s, 1), pictures_a_second=round(self.frames / s, 1), eyes_a_second=round(self.eyes / s, 1),
                    skipped_late=len(self.old), work_ms=round(self.work / max(1, self.frames) * 1e3, 1),
                    processor_percent=round((time.process_time() - self.cpu0) / s / os.cpu_count() * 100, 1))

    def _clear(self):
        for q in self._wait.values():
            q.clear()

    def _pictures(self):
        """-> (picture, when it was taken)."""
        if self.source:
            for img in self.source():
                yield img, time.perf_counter()
            return
        from . import camera
        name = camera.pick()
        knob = camera.Controls(name)                         # in weak light it would drop to 7 pictures a second
        was = knob.get(camera.KEEP_RATE)
        self.kept_rate = bool(was) and knob.set(camera.KEEP_RATE, 0, was[1])
        box = None
        try:
            box = opened(name)
            yield from fresh(box.demux(video=0), dropped=self.old)
        finally:
            if box:
                box.close()
            if was:
                knob.set(camera.KEEP_RATE, *was)               # as it was
            knob.close()

    def _read(self):
        try:
            for n, new in enumerate(self._pictures()):
                if self._stop:
                    break
                with self._new:                                # the eyes take the newest, the hand every one
                    if self.want_hand:
                        self._wait["hand"].append(new)
                    if not self.no_eyes and not (self.want_hand and n % 2):         # with the hand on, the eyes get every second picture
                        self._wait["eyes"].append(new)
                    self._new.notify_all()
        except Exception as e:
            self.part, self.error = "camera", f"{type(e).__name__}: {e}"
        self._clear()

    def _next(self, who):
        """The next picture for the eyes or the hand, or None after a short wait."""
        with self._new:
            if not self._wait[who]:
                self._new.wait(.2)
            return self._wait[who].popleft() if self._wait[who] else None

    def _measure_eyes(self):
        try:
            self._face = face = track.Face()
            while not self._stop:
                if new := self._next("eyes"):
                    a = time.perf_counter()
                    img, t = new
                    f = face(img)
                    self.face_points = face.last / img.size[0] if f and face.last is not None else None
                    if f:
                        self.face_seen = t
                        if self.gaze:
                            g = self.gaze(img, face.last)
                            f = None if g is None else (np.concatenate([f[0], g]), *f[1:])
                    if f:
                        self.looks.append((t, *f))
                    del img, new
                    self.eyes += 1
                    self.frames += not self.want_hand
                    self._work["eyes"] += time.perf_counter() - a
        except Exception as e:
            self.part, self.error = "eyes", f"{type(e).__name__}: {e}"

    def _measure_hand(self):
        try:
            both, lead = hands.Hands(), Lead()
            while not self._stop:
                if new := self._next("hand"):
                    a = time.perf_counter()
                    img, t = new
                    found = both(img)
                    one = lead(found)
                    if self.show and self.frames % 2 == 0:
                        self.view = img.reduce(2), [(h["points"] / img.size[0], h is one) for h in found if "points" in h]
                    h = one and (one["ratio"], one["space"], one["size"])
                    if h:
                        self.hand_seen = t
                    if self.on_hands:
                        self.on_hands(found, one, t)
                    if self.on_hand:
                        last = self._face.last if self._face else None
                        at = last[[1, 10, 152, 234, 454], :2].reshape(-1) / img.size[0] if last is not None else np.full(10, np.nan)
                        self.on_hand(h, t, None if h is None else np.concatenate([one["more"], at]))
                    del img, new
                    self.frames += 1
                    self._work["hand"] += time.perf_counter() - a
        except Exception as e:
            self.part, self.error = "hand", f"{type(e).__name__}: {e}"

    def since(self, t0, t1=1e18):
        """Looks between two moments, without blinks."""
        got = [l for l in list(self.looks) if t0 <= l[0] <= t1]
        if not got:
            return []
        usual = sorted(l[1][10] for l in list(self.looks))[len(self.looks) // 2]
        return [l for l in got if l[1][10] > usual * .55]
