"""Self-check for the prompt engineer: turn parsing never loses his words, and
the session sends everything on a fresh session, then only the newest message
on a resumed one. No network.
Run: python test_prompt_engineer.py
     python test_prompt_engineer.py --live   (a real `claude -p` conversation
     on your Claude plan: prints each JSON turn)"""
import json
import sys

import dial_app as d

P = d._parse_prompt_turn

# ---- structured output (what --json-schema returns)
t = P({"structured_output": {
    "prompt": " Goal: fix login ", "insights": ["You said MySQL, earlier Postgres", 3, ""],
    "questions": [{"q": "Which DB?", "options": ["MySQL", "Postgres", 1, "a", "b", "c"]},
                  "Deadline?", {"q": ""}, {"q": "x"}, {"q": "y"}],
    "ready": True}})
assert t["prompt"] == "Goal: fix login" and t["raw"] is False
assert t["insights"] == ["You said MySQL, earlier Postgres"]
assert [q["q"] for q in t["questions"]] == ["Which DB?", "Deadline?", "x"]  # max 3
assert t["questions"][0]["options"] == ["MySQL", "Postgres", "a", "b"]       # max 4
assert t["ready"] is False            # never "ready" with questions still open

# ---- JSON only in the text, fenced, with chatter around it
t = P({"result": 'Sure:\n```json\n{"prompt": "P", "insights": [], "questions": [], "ready": true}\n```'})
assert t["prompt"] == "P" and t["ready"] is True and not t["raw"]
assert P('{"prompt": "plain string reply", "ready": false}')["prompt"] == "plain string reply"

# ---- bad JSON: the raw text is shown, never dropped
t = P({"result": "Here is your prompt: do the thing {broken"})
assert t["raw"] and t["prompt"] == "Here is your prompt: do the thing {broken"
assert t["questions"] == [] and t["ready"] is False and t["insights"]
t = P({"structured_output": {"prompt": "   "}, "result": ""}, fallback="his words")
assert t["prompt"] == "his words"     # empty everything: his own words
assert P(None, "his words")["prompt"] == "his words"
assert P({"structured_output": "nope", "result": "[1, 2]"}, "w")["prompt"] == "[1, 2]"

# ---- the session: everything first, then only the newest, resumed
sent = []


def fake(reply):
    def run(msg):
        sent.append((msg, s.started, s.sid))
        return reply
    return run


s = d.PromptSession(target=123, run=fake({"structured_output": {
    "prompt": "P1", "insights": [], "questions": [{"q": "Q?", "options": ["a", "b"]}],
    "ready": False}}))
s.said.append("What I dictated:\nfix it")
first = s.send()
assert first["prompt"] == "P1" and s.started and sent[-1][1] is False
s.said.append("My answers:\n- a")
s.send()
assert sent[-1][0] == "My answers:\n- a" and sent[-1][1] is True
assert sent[-1][2] == sent[0][2]      # same session id, resumed

# a failed call keeps the last prompt and starts a fresh session next time
sid = s.sid
s._run = fake(None)
s.said.append("More from me:\nalso Y")
t = s.send()
assert t["prompt"] == "P1" and t["raw"] and not s.started and s.sid != sid
s._run = fake({"is_error": True, "result": "Not logged in"})
s.send()
assert sent[-1][0] == "\n\n".join(s.said)   # the retry carries everything
s._run = fake({"structured_output": {"prompt": "P2", "insights": [], "questions": [], "ready": True}})
assert s.send()["prompt"] == "P2" and s.started

# a first call that fails shows his words, not nothing
s2 = d.PromptSession(run=lambda m: None)
s2.said.append("raw words")
assert s2.send()["prompt"] == "raw words"

print("ok")

if "--live" in sys.argv:
    assert d.CLAUDE_CLI, "Claude Code not found"
    live = d.PromptSession()
    live.said.append(
        "What I dictated (raw speech-to-text, may have recognition errors):\n"
        "يعني I want you to um fix the the dialer retry thing, when a call "
        "fails it should retry three times, actually no make it five, and use "
        "the Telnyx number from the env not the hardcoded one, and don't touch "
        "the MLS workspace. Also it should text the lead after the last try "
        "and I think we said retry every 10 minutes, or was it 30, لازم يبقى "
        "شغال before Monday")
    for step in range(3):
        turn = live.send()
        print(f"\n--- turn {step + 1} (session {live.sid}) ---")
        print(json.dumps(turn, ensure_ascii=False, indent=2))
        if not turn["questions"]:
            break
        live.said.append("My answers:\n" + "\n".join(
            f'- "{q["q"]}": {q["options"][0] if q["options"] else "skip it"}'
            for q in turn["questions"]))
