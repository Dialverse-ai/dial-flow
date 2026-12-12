"""Self-check for the Dynamic Island bridge (POST /voice): the state mapping,
delivery order, the live level while recording, that a dead island never raises
or blocks, and that the bar stays down only while the island answers. Touches
neither the real island nor any hotkey.
Run: python test_notch.py"""
import http.server
import json
import socket
import threading
import time
import types

import dial_app as d

# ---- the state mapping
assert d._notch_event("recording") == ("listening", "Listening")
assert d._notch_event("recording", "limit") == ("listening", "Listening")
assert d._notch_event("transcribing", "1/3") == ("working", "Transcribing")
assert d._notch_event("cleaning") == ("working", "Cleaning up")
assert d._notch_event("idle") == ("end", "")
assert d._notch_event("idle", "Cancelled") == ("done", "Cancelled")
assert d._notch_event("idle", "Nothing heard - skipped") == ("done", "Nothing heard - skipped")
assert d._notch_event("error", "Mic error: x") == ("error", "Mic error: x")
assert d._notch_event("error") == ("error", "Error")
assert d._notch_event("nonsense") is None

d.NOTCH_PROBE_S = 0.05
d.NOTCH_ERROR_HOLD_S = 0.05
d.NOTCH_NOTE_S = 0.05
d.NOTCH_BUSY_S = 0.02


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
dead._post({"state": "end"})
took = time.perf_counter() - t
assert took < d.NOTCH_TIMEOUT_S * 2, f"blocked {took:.2f}s"
assert not dead.alive()


# ---- a live island: order holds, levels stream, an error clears itself, loss is noticed
class Island(http.server.BaseHTTPRequestHandler):
    posts = []
    press = None        # a button "pressed on the island", handed back once

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
        assert self.path == "/voice" and body["source"] == "dialflow", (self.path, body)
        self.posts.append(body)
        press, Island.press = Island.press, None
        if press:
            out = json.dumps({"action": press}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)
        else:
            self.send_response(204)
            self.end_headers()

    def do_GET(self):
        self.send_response(200)
        self.end_headers()

    def log_message(self, *a):
        pass


def states():
    out = []
    for p in Island.posts:              # repeats collapsed: the order is what matters
        if not out or out[-1] != (p["state"], p.get("label", "")):
            out.append((p["state"], p.get("label", "")))
    return out


server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Island)
threading.Thread(target=server.serve_forever, daemon=True).start()
downs, pressed = [], []
undo_ok = [False]
live = d.Notch(port=server.server_address[1], on_down=lambda: downs.append(1),
               level=lambda: 0.42, mode=lambda: "command",
               on_action=pressed.append, undo_ok=lambda: undo_ok[0], undo_s=0.3)
assert wait_for(live.alive), "boot check must find a live island"
for state in ("recording", "idle"):     # the short tap: `end` must come last
    live.send(state)
assert wait_for(lambda: states()[-1:] == [("end", "")] and len(states()) >= 3)
assert states() == [("end", ""), ("listening", "Listening"), ("end", "")], states()
# A long take streams the level many times a second, with the take's mode.
Island.posts.clear()
live.send("recording")
assert wait_for(lambda: len(Island.posts) >= 4), Island.posts
assert all(p["level"] == 0.42 and p["mode"] == "command" for p in Island.posts), Island.posts
live.send("idle")
assert wait_for(lambda: Island.posts[-1]["state"] == "end")
time.sleep(0.15)
assert [p for p in Island.posts if p["state"] == "listening" and p is Island.posts[-1]] == [],     "levels must stop once idle"
# Buttons: the island lists them per state, and a press comes back to on_action.
Island.posts.clear()
live.send("transcribing")
assert wait_for(lambda: Island.posts and Island.posts[-1]["state"] == "working")
assert Island.posts[-1]["actions"] == ["open", "cancel"], Island.posts[-1]
assert Island.posts[-1]["sub"] == "Esc cancels"
Island.press = "cancel"
assert wait_for(lambda: pressed == ["cancel"]), pressed
time.sleep(0.1)
assert pressed == ["cancel"], "a press is acted on once"
# A cancelled take that can be undone offers Undo for its window, then clears.
Island.posts.clear()
undo_ok[0] = True
live.send("idle", "Cancelled")
assert wait_for(lambda: Island.posts and Island.posts[-1]["state"] == "done")
assert Island.posts[-1]["actions"] == ["undo", "open"] and Island.posts[-1]["sub"] == "", Island.posts[-1]
assert wait_for(lambda: Island.posts[-1]["state"] == "end", 2)
# Without undo (or a skipped take) it's a short note, no buttons.
Island.posts.clear()
undo_ok[0] = False
live.send("idle", "Cancelled")
assert wait_for(lambda: Island.posts and Island.posts[-1]["state"] == "done")
assert Island.posts[-1]["actions"] == []
assert wait_for(lambda: Island.posts[-1]["state"] == "end")
Island.posts.clear()
live.send("error", "Mic error")
assert wait_for(lambda: states()[-1:] == [("end", "")]), states()
assert states() == [("error", "Mic error"), ("end", "")], states()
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
