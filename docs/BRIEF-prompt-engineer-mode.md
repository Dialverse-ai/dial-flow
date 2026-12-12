# Brief: Dial Flow "Prompt Engineer" mode (Mazen, 2026-12-11)

From: hub session. For: the Dial Flow session (repo `D:\Dialverse-AI\yalla-flow`, remote `Dialverse-ai/dial-flow`).

## What Mazen asked for (his words, cleaned)
Now that Flow cleanup runs on Claude Code (v5.7.0, `claude -p`), he wants a mode where that Claude Code session acts as
his **senior prompt engineer**:
1. He dictates (the recording, as today).
2. It **reformats** what he said into a better prompt: organized, more specific, nothing he said lost.
3. It's his **second pair of eyes**: if something he said is wrong, contradictory, risky or missing, it says so with a
   short insight, not silently "fixes" it.
4. It **keeps asking him questions** until the prompt is right, shown as a **mini pop-up** (only when a question is
   actually needed). He answers by voice or by clicking an option.
5. When he says it's good, the final prompt is **pasted into the session/window he wants**.

## Suggested shape (adjust to the code; ask Mazen before guessing on the open points)
- A new mode next to cleanup / notebook / command mode, on its own hotkey or a toggle in the pill.
- One **multi-turn** Claude Code conversation per prompt (`claude -p` with `--session-id` / `--resume` so the
  questions and answers stay in context), not one-shot Haiku. Use a stronger model than cleanup (Sonnet/Opus) since
  this is the thinking part; keep cleanup on Haiku.
- Each turn returns structured JSON: `{ prompt, insights: [..], questions: [{ q, options: [..] }], ready: bool }`.
  - `insights`: things that look wrong or risky in what he said, each one line.
  - `questions`: at most 1-3, only ones that change the prompt. Empty when nothing's needed, and then no pop-up.
- Pop-up: small card near the pill/island: the question, 2-4 option buttons, "answer by voice" (records, transcribes,
  feeds back as his answer), "skip", and "looks good, paste it".
- Final prompt preview the user can read before it goes anywhere.
- **Paste target:** remember the window that had focus when he started (the app already tracks `prev_hwnd`), let him
  pick another open window from a short list, then paste (clipboard + Ctrl+V, restore his clipboard after).

## Rules for the prompt-engineer's system prompt
- Keep every fact, name, number and instruction he gave. Never invent requirements.
- Structure: goal, context, exact asks (ordered), constraints / don'ts, done-when. Plain words, no corporate filler.
- Point out problems plainly: "you said X, but earlier Y; which one?" Recommend, don't lecture.
- His language mix (Arabic + English) in, English prompt out unless he says otherwise.

## Open points to confirm with Mazen before building
1. After pasting: press Enter (send) automatically, or leave it for him to send?
2. Hotkey for the new mode.
3. Should "the session I want" also include sending straight to a named Claude Code session (SendMessage-style), or is
   pasting into the focused / picked window enough?

## Done when
- Mazen dictates a messy ask, gets a clean prompt + insights, answers a pop-up question by voice, approves, and it lands
  in the chosen window. Proven on the built exe, not just from source (see memory: drive the BUILT exe).
- Released as a new version with the self-updater picking it up.
