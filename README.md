# Voice Assistant for Windows

Speak a command and the laptop does it. Speech recognition runs locally with
Whisper, and Claude tool use decides which action to run.

> "Create a folder called Invoices on my desktop and open Excel."

## How it works

```
microphone -> Whisper (local) -> Claude (chooses an action) -> actions.py (checks and runs it) -> spoken reply
```

| File | Job |
|---|---|
| `assistant/voice.py` | Microphone to text, text to speech |
| `assistant/brain.py` | Conversation with Claude and the tool loop |
| `assistant/actions.py` | The actions and all safety checks |
| `assistant/window.py` | App window: state and background work |
| `assistant/window.html` | App window: the page you see |
| `assistant/config.py` | Allowed folders and apps |
| `apps.json` | Apps it may open |

## Safety

- Claude cannot run free commands. It can only choose from the actions in `actions.py`.
- Folders are limited to Desktop, Documents and Downloads.
- Only apps listed in `apps.json` can be opened.
- Moving a file needs your confirmation: a button in the window, or typing `y` in
  the terminal. The code enforces this, so Claude cannot skip it.
- It moves one file at a time and never overwrites.
- There is no delete or send action.

## Privacy

Audio stays on the laptop. The recognised text, and the names and paths of files
found by a search, are sent to the Claude API.

## Setup (PowerShell, Python 3.12)

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
copy .env.example .env
notepad .env
```

Paste your Claude API key after `ANTHROPIC_API_KEY=` and save.

## Run

```powershell
.venv\Scripts\python -m assistant --text   # type commands, try this first
.venv\Scripts\python -m assistant          # speak commands
.venv\Scripts\python -m assistant --window # app window: speak or type
```

The first voice run downloads the speech model, so it takes a few minutes.

## Tests

```powershell
.venv\Scripts\python -m pytest
```

The tests use a fake Claude, so they need no API key and cost nothing.

## Add an app

Add a line to `apps.json`: the name you say, then the program or its full path.

```json
"vs code": "C:\\Users\\YOU\\AppData\\Local\\Programs\\Microsoft VS Code\\Code.exe"
```
