# Voice Assistant for Windows

Read `README.md` for how the code works, setup and commands. This file holds the
decisions, rules and plan.

## Goal

A voice assistant for the owner's Windows laptop: speak a command and it is done.
It is a personal portfolio project, so it should be safe, tested, easy to read
and easy to show in a one-minute demo.

The owner is an experienced .NET, React and SQL Server developer who is learning
Python. Explain Python-specific ideas briefly, comparing with C# where it helps.

## Decisions already made

- Speech recognition runs on the laptop (faster-whisper), so audio stays private.
- Claude tool use chooses the action. The code checks every input and runs it.
- The assistant has a fixed list of actions. It does not "run anything", because
  a misheard word could do real damage.
- It works only in Desktop, Documents and Downloads, and opens only the apps in
  `apps.json`.
- Languages: English first, then Malayalam and some Finnish.

## Status

Built: create folder, open app, find file, text mode, voice mode, app window,
move file, "Hey Adam" wake word, 83 tests.

Checked on the owner's Windows laptop (17 December 2026): all tests, live
Claude API, app window, create folder, open app, find file, move file,
microphone and spoken replies.

## Plan

Work on one step at a time, in this order. Update this list when a step is done.

1. [x] Set up on this laptop. Get the tests, text mode and voice mode working.
2. [x] Add an app window (pywebview) with a Jarvis-like look.
3. [x] Add moving files, with a confirmation before anything moves.
4. [x] Add a wake word, so pressing Enter is not needed. "Hey Jarvis" worked 5
   times out of 5 live (19 December 2026).
5. [ ] Change the wake word and name to "Hey Adam". Train the model with
   livekit-wakeword in WSL (`~/hey-adam`), and test it on the owner's recordings
   before switching. In public, say only "named after my two children".
   Trained and switched. On recordings (21 December 2026): 10 of 10 accepted
   (8 certain, 2 confirmed by Whisper), no false accepts in 30 seconds of talk or
   10 "Hey Jarvis" clips. Left: a live check with the microphone.
6. [ ] Publish on GitHub with a one-minute demo video.
7. [ ] Try Malayalam and Finnish, and note how accurate they are.

## Rules

- Every laptop action goes in `assistant/actions.py`, with its input checks there.
- Never add a tool that runs free shell commands or code.
- Move, delete and send actions must ask the user first. The code must enforce
  this, not only the prompt.
- Never loosen a safety check or skip a test to make something pass.
- Every new action needs tests, including inputs that must be refused.
- Tests use a fake Claude and temporary folders: no API calls, no real files.
- Never read, print or commit `.env`. The owner adds the API key himself.
- Keep it simple: no new library or layer unless the current step needs it.
- Build one feature, run the tests, explain it, then wait before the next one.

## Commands (PowerShell)

```powershell
.venv\Scripts\python -m pytest              # tests
.venv\Scripts\python -m assistant --text    # typed commands
.venv\Scripts\python -m assistant           # voice
.venv\Scripts\python -m assistant --window  # app window
```

The assistant waits for keyboard and microphone input, so ask the owner to run it
in his own terminal window.

## Next project

An electricity planner for Finland: it uses hourly prices and weather to suggest
the cheapest time for the sauna, washing machine or car charging. It will be a
separate repository. Do not add it here.
