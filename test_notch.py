"""Self-check for the NotchPixel bridge: the state mapping, delivery order, that
a dead island never raises or blocks, and that the bar stays down only while
the island answers. Touches neither the real island nor any hotkey.
Run: python test_notch.py"""
import http.server
import socket
import threading
import time
import types
import urllib.parse

import dial_app as d

# ---- the state mapping
assert d._notch_event("recording") == ("working", "Listening")
assert d._notch_event("recording", "limit") == ("working", "Listening")
assert d._notch_event("transcribing", "1/3") == ("thinking", "Transcribing")
assert d._notch_event("cleaning") == ("thinking", "Cleaning up")
assert d._notch_event("idle", "Cancelled") == ("end", "")
assert d._notch_event("error", "Mic error: x") == ("error", "Mic error: x")
assert d._notch_event("error") == ("error", "Error")
assert d._notch_event("nonsense") is None

d.NOTCH_PROBE_S = 0.05
d.NOTCH_ERROR_HOLD_S = 0


def wait_for(cond, secs=3):
    end = time.time() + secs
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.01)
    return False


# ---- an unreachable island: no raise, no block beyond the timeout
with socket.socket() as s:
    s.bind(("127.0.0.1", 0))
    dead_port = s.getsockname()[1]
dead = d.Notch(port=dead_port)
t = time.perf_counter()
for _ in range(5):
    dead.send("recording")
    dead.send("error", "boom")
assert time.perf_counter() - t < 0.01, "send() must never wait on the network"
t = time.perf_counter()
assert dead._ask("POST", data="{}") is None
took = time.perf_counter() - t
assert took < d.NOTCH_TIMEOUT_S * 2, f"blocked {took:.2f}s"
assert not dead.alive()


# ---- a live island: order holds, an error row clears itself, loss is noticed
class Island(http.server.BaseHTTPRequestHandler):
    events = []
    notices = []

    def do_POST(self):
        url = urllib.parse.urlparse(self.path)
        q = urllib.parse.parse_qs(url.query)
        self.rfile.read(int(self.headers.get("Content-Length", 0)))
        if url.path == "/notify":
            self.notices.append(q["body"][0])
        else:
            self.events.append((q["event"][0], q.get("detail", [""])[0]))
        self.send_response(202)
        self.end_headers()

    def do_GET(self):
        self.send_response(400)
        self.end_headers()

    def log_message(self, *a):
        pass


server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Island)
threading.Thread(target=server.serve_forever, daemon=True).start()
downs = []
live = d.Notch(port=server.server_address[1], on_down=lambda: downs.append(1))
assert wait_for(live.alive), "boot check must find a live island"
for state in ("recording", "idle"):     # the short tap: `end` must come last
    live.send(state)
assert wait_for(lambda: len(Island.events) >= 3)
assert Island.events == [("end", ""), ("working", "Listening"), ("end", "")], \
    Island.events
Island.events.clear()
live.send("error", "Mic error")
assert wait_for(lambda: len(Island.events) >= 2)
assert Island.events == [("error", "Mic error"), ("end", "")], Island.events
# A long take keeps re-sending its notice so the bubble stays open; idle stops it.
Island.events.clear()
Island.notices.clear()
d.NOTCH_NOTICE_EVERY_S = 0.02
live.send("recording")
assert wait_for(lambda: len(Island.notices) >= 3), Island.notices
assert set(Island.notices) == {"Listening"}, Island.notices
live.send("idle")
assert wait_for(lambda: ("end", "") in Island.events), Island.events
time.sleep(0.05)
settled = len(Island.notices)
time.sleep(0.1)
assert len(Island.notices) == settled, "notices must stop once idle"
server.shutdown()
server.server_close()
assert wait_for(lambda: downs == [1]), "losing the island must be noticed"
assert not live.alive()


# ---- the bar: nothing touches the window while the island answers
class Bar:
    native = None

    def __init__(self):
        self.calls = []
        for name in ("show", "hide", "move", "resize"):
            setattr(self, name,
                    lambda *a, name=name: self.calls.append(name))

    def evaluate_js(self, code):
        pass


def app(island_up):
    a = d.DialFlow.__new__(d.DialFlow)
    a.settings = dict(d.DEFAULT_SETTINGS)
    a.quitting = False
    a.main_win = None
    a.pill_win = Bar()
    a._last_state = ("idle", "")
    a._round_pill = lambda *_: None     # needs a real window handle
    a.notch = types.SimpleNamespace(alive=lambda: a.up,
                                    send=lambda *_: None)
    a.engine = types.SimpleNamespace(
        started_at=time.time(), recording=False, mic_name=lambda: "",
        undo_available=lambda: False)
    a.up = island_up
    return a


a = app(True)
for state in ("recording", "transcribing", "cleaning", "idle", "error"):
    a._on_state(state, "")
time.sleep(0.2)
assert a.pill_win.calls == [], a.pill_win.calls     # move()/resize() reveal it
assert a._pill_hidden_by_policy()
a._on_state("transcribing", "")
assert a._busy(), "Esc must still cancel while the island shows Transcribing"
a._on_state("idle", "")
assert not a._busy()

a = app(False)                                      # island closed: normal bar
a._on_state("recording", "")
assert "show" in a.pill_win.calls, a.pill_win.calls
assert not a._pill_hidden_by_policy()

a = app(True)                                       # lost it mid-take
a._on_state("recording", "")
assert a.pill_win.calls == []
a.up = False
a._notch_down()
assert "show" in a.pill_win.calls, a.pill_win.calls

a = app(True)                                       # lost it while idle
a._on_state("idle", "")
a.up = False
a._notch_down()
assert a.pill_win.calls == [], "the follower brings an idle tab back, not this"

print("ok")
