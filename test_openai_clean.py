"""Self-check for cleanup routing: his own OpenAI key goes first, and any
OpenAI failure falls back to the Claude plan. No network, no real key.
Run: python test_openai_clean.py"""
import types

import requests

import dial_app as d


class Resp:
    def __init__(self, ok, body):
        self.ok, self._body, self.status_code = ok, body, 200 if ok else 500

    def json(self):
        return self._body


def engine(post):
    e = d.Engine.__new__(d.Engine)
    e._http = types.SimpleNamespace(post=post)
    e._chat_cli = lambda prompt: "from claude"
    e._chat_cohere = lambda prompt: "from cohere"
    return e


d.os.environ.pop("ANTHROPIC_API_KEY", None)
d.CLAUDE_CLI = "claude.exe"
seen = {}


def good(url, headers, json, timeout):
    seen.update(url=url, auth=headers["Authorization"], model=json["model"])
    return Resp(True, {"choices": [{"message": {"content": " cleaned "}}]})


d._personal_openai_key = lambda: "sk-test"
assert engine(good)._chat("x") == "cleaned"
assert seen["auth"] == "Bearer sk-test" and seen["model"] == d.OPENAI_CLEAN_MODEL
assert seen["url"].startswith("https://api.openai.com/")

# HTTP error, network error, garbage: all fall back to the Claude plan
assert engine(lambda *a, **k: Resp(False, {}))._chat("x") == "from claude"


def boom(*a, **k):
    raise requests.ConnectionError("offline")


assert engine(boom)._chat("x") == "from claude"
assert engine(lambda *a, **k: Resp(True, {"nope": 1}))._chat("x") == "from claude"

# no personal key: straight to the Claude plan, OpenAI never called
d._personal_openai_key = lambda: None
assert engine(lambda *a, **k: (_ for _ in ()).throw(AssertionError("called")))._chat("x") == "from claude"

print("ok")
