# Adam: a private voice assistant for Windows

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
| `assistant/wake.py` | "Hey Adam": waits for the wake word, then catches the command |
| `assistant/record_voice.py` | Saves clips of your voice, to check and tune the wake word |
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

Audio stays on the laptop. "Hey Adam" is off when the app starts. While it is on,
the microphone stays open, but sound before the wake word is thrown away. A weak
match counts only if Whisper, on the laptop, also hears "Hey Adam". If other speech
still triggers it by mistake, the words that follow are sent as a command.

While it is on, the window shows how well the last sound matched "Hey Adam". 50%
or more is a certain match, 5% to 50% is a weak one. You can also click once and
speak: the command is sent when you stop talking.

`--record-voice` saves clips of your voice in `my_voice`, on this laptop only. Git
ignores that folder. The assistant does not use the clips yet.

The recognised text, and the names and paths of files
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
.venv\Scripts\python -m assistant --record-voice # save clips of your voice
```

The first voice run downloads the speech model, so it takes a few minutes.

## Tests

```powershell
.venv\Scripts\python -m pytest
```

The tests use a fake Claude, so they need no API key and cost nothing.

## Credits

"Hey Adam" is our own wake word model (`assistant/hey_adam.onnx`), trained on
computer-generated voices with
[LiveKit WakeWord](https://github.com/livekit/livekit-wakeword) (Apache 2.0). It is
named after my two children. The speech detector is Silero VAD, through
[openWakeWord](https://github.com/dscripka/openWakeWord), downloaded the first time.

## Add an app

Add a line to `apps.json`: the name you say, then the program or its full path.

```json
"vs code": "C:\\Users\\YOU\\AppData\\Local\\Programs\\Microsoft VS Code\\Code.exe"
```
