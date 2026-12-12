"""Self-check for live transcription (LiveAsr + Engine._live_text): pieces are
cut in pauses, cover the take end to end with no gap or overlap, and the final
text is the pieces plus the tail, in order. A failed piece falls back to the
whole take. No mic, no model: a fake ASR names each piece by its time span.
Run: python test_live.py"""
import threading
import time

import numpy as np

import dial_app as d

SR = d.SAMPLE_RATE
d.LiveAsr.TICK_S = 0.01


def speechy(seconds, pause_every=3.0, pause=0.4):
    """A tone with silent pauses every `pause_every` s; returns audio and the pause spans."""
    t = np.arange(int(seconds * SR)) / SR
    audio = (0.2 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
    pauses = []
    k = pause_every
    while k < seconds:
        a, b = int(k * SR), int((k + pause) * SR)
        audio[a:b] = 0
        pauses.append((a, b))
        k += pause_every + pause
    return audio, pauses


class FakeAsr:
    def __init__(self, fail_on=None):
        self.calls, self.fail_on = [], fail_on
        self.device = "fake"

    def transcribe(self, audio, lang):
        self.calls.append(len(audio))
        if self.fail_on is not None and len(self.calls) == self.fail_on:
            raise RuntimeError("GPU fell over")
        return f"<{len(audio)}>"


def record(live, audio, speed=50.0):
    """Feeds `audio` in 100 ms blocks, `speed` times faster than real time."""
    block = SR // 10
    for i in range(0, len(audio), block):
        live.feed(audio[i:i + block].copy())
        time.sleep(0.1 / speed)


# ---- pieces land in pauses and tile the take
audio, pauses = speechy(70)
asr = FakeAsr()
live = d.LiveAsr("en", enhance=False, asr=asr)
record(live, audio)
pieces, cut = live.finish()
assert len(pieces) >= 2, pieces
sizes = [int(p[1:-1]) for p in pieces]
assert sum(sizes) == cut, "pieces cover [0, cut) with no gap or overlap"
edge = 0
for s in sizes:
    edge += s
    assert any(a <= edge <= b for a, b in pauses), f"cut at {edge / SR:.2f}s is not in a pause"
assert all(s >= d.LIVE_MIN_S * SR for s in sizes), sizes

# ---- the engine joins pieces + tail, and only for the exact take it belongs to
eng = d.Engine.__new__(d.Engine)
d.LOCAL_ASR = FakeAsr()
live = d.LiveAsr("en", enhance=False, asr=FakeAsr())
record(live, audio)
eng._live_for = {id(audio): (live, len(audio))}
text = eng._live_text(audio, "en")
parts = [int(p[1:-1]) for p in text.split()]
assert sum(parts) == len(audio), (parts, len(audio))
assert d.LOCAL_ASR.calls == [parts[-1]], "only the tail is transcribed at the end"
assert eng._live_text(audio, "en") is None, "used once"
other = audio[:-1].copy()
eng._live_for = {id(other): (d.LiveAsr("en", False, FakeAsr()), len(audio))}
assert eng._live_text(other, "en") is None, "a different length is not this take"

# ---- a failed piece: no live text, the caller transcribes the whole take
live = d.LiveAsr("en", enhance=False, asr=FakeAsr(fail_on=1))
record(live, audio)
assert live.finish() is None

# ---- a short take never cuts
live = d.LiveAsr("en", enhance=False, asr=FakeAsr())
record(live, speechy(12)[0])
assert live.finish() == ([], 0)

print("ok")
