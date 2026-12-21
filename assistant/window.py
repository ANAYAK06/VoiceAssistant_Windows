"""The app window: what the page can ask for, and the work done behind it.

The page (window.html) calls the public methods below and asks poll() for news
several times a second. Slow work runs on one background thread, so the window
never freezes. In C# terms: a small controller with one queued worker.
"""

import ctypes
import queue
import threading
from pathlib import Path

import numpy as np

from .wake import WAKE_PHRASE, CommandCatcher, has_wake_word, without_wake_word

PAGE = Path(__file__).with_name("window.html")
ICON = Path(__file__).with_name("icon.ico")


class WindowApp:
    """Only public methods reach the page. pywebview hides names starting with _."""

    def __init__(self, brain, load_voice, load_wake=None):
        self._brain = brain
        self._load_voice = load_voice  # returns (listener, speak)
        self._load_wake = load_wake  # returns (models, microphone)
        self._wake_parts = None
        self._wake_state = "off"  # off, starting or on
        self._wake_stop = threading.Event()
        self._wake_thread: threading.Thread | None = None
        self._catching = False  # recording a command after the wake word
        self._clicked = False  # the user clicked to speak while hands-free is on
        self._cut_short = False
        self._wake_level = 0.0
        self._wake_match = 0.0  # best recent score, shown so problems are visible
        self._listener = None
        self._speak = None
        self._muted = False
        self._status = "loading"
        self._messages: list[dict] = []
        self._question: dict | None = None  # waiting for Move or Cancel
        self._asked = 0
        self._reply: queue.Queue = queue.Queue()
        self._lock = threading.Lock()
        self._jobs: queue.Queue = queue.Queue()
        self._jobs.put(self._connect_voice)
        # daemon: closing the window also ends this thread.
        threading.Thread(target=self._work, daemon=True).start()

    # --- called by the page -------------------------------------------------

    def poll(self, seen: int) -> dict:
        """Return the current state and the messages after the first `seen`."""
        return {
            "status": self._status,
            "voice": self._listener is not None,
            "muted": self._muted,
            "wake": self._wake_state,
            "match": self._wake_match if self._wake_state == "on" else 0.0,
            "level": self._level(),
            "question": self._question,
            "messages": self._messages[max(0, int(seen)) :],
        }

    def send(self, text: str) -> bool:
        """Handle a typed command. False means the assistant is busy."""
        text = str(text).strip()
        if not text or not self._change("ready", "thinking"):
            return False
        self._jobs.put(lambda: self._answer(text))
        return True

    def toggle_mic(self) -> None:
        """Start listening, or stop and handle what was said.

        With hands-free on, the command also ends by itself after a silence.
        """
        if self._listener is None:
            return
        if self._catching or self._clicked:
            self._cut_short = True
        elif self._wake_state == "on" and self._change("ready", "listening"):
            self._cut_short = False
            self._clicked = True
        elif self._change("ready", "listening"):
            self._jobs.put(self._listener.start)
        elif self._change("listening", "thinking"):
            self._jobs.put(self._hear)

    def answer_question(self, question_id: int, yes: bool) -> None:
        """Answer the question on screen. The id stops a late click answering the next one."""
        with self._lock:
            if self._question is None or self._question["id"] != question_id:
                return
            self._question = None
            self._status = "thinking"
        self._reply.put(yes is True)

    def toggle_wake(self) -> None:
        """Turn hands-free listening on or off. It is off when the app starts."""
        with self._lock:
            if self._listener is None or self._load_wake is None:
                return
            if self._wake_state != "off":
                self._wake_stop.set()
                self._wake_state = "off"
                return
            self._wake_state = "starting"
            self._wake_stop = threading.Event()
            self._wake_thread = threading.Thread(
                target=self._wait_for_wake_word, args=(self._wake_stop, self._wake_thread), daemon=True
            )
            self._wake_thread.start()

    def toggle_mute(self) -> None:
        self._muted = not self._muted

    # --- background thread --------------------------------------------------

    def _work(self) -> None:
        while True:
            job = self._jobs.get()
            try:
                job()
            except Exception as error:  # the window must survive any failure
                self._add("error", f"Something went wrong: {error}")
                self._status = "ready"
            finally:
                self._jobs.task_done()

    def _connect_voice(self) -> None:
        try:
            self._listener, self._speak = self._load_voice()
        except Exception as error:
            self._add("error", f"Voice is off, but you can type. {error}")
        self._status = "ready"

    def _hear(self) -> None:
        text = self._listener.stop()
        if text:
            self._answer(text)
        else:
            self._add("note", "I didn't hear anything.")
            self._status = "ready"

    def _answer(self, text: str) -> None:
        self._add("you", text)
        answer = self._brain.ask(text, report=lambda line: self._add("action", line.strip()))
        self._add("assistant", answer)
        if self._speak and not self._muted:
            self._status = "speaking"
            self._speak(answer)
        self._status = "ready"

    def _confirm(self, question: str) -> bool:
        """Show a question and wait, on the background thread, for a button click."""
        with self._lock:
            self._asked += 1
            self._question = {"id": self._asked, "text": question}
            self._status = "confirm"
        return self._reply.get()

    # --- hands-free thread --------------------------------------------------

    def _wait_for_wake_word(self, stop: threading.Event, previous: threading.Thread | None) -> None:
        try:
            if previous:
                previous.join()  # never two at once
            if self._wake_parts is None:
                self._wake_parts = self._load_wake()
            models, microphone = self._wake_parts
            catcher = CommandCatcher(models)
            clean = True
            for frame in microphone(stop):
                if stop.is_set():
                    break
                if self._wake_state == "starting":
                    self._wake_state = "on"
                self._wake_level = float(np.sqrt(np.mean((frame / 32768) ** 2)))
                if self._clicked:
                    catcher.start_now()
                    clean = False
                    self._catching, self._clicked = True, False
                if self._catching:
                    if catcher.command_finished(frame) or self._cut_short:
                        self._catching = False
                        self._handle_caught(catcher)
                elif self._status != "ready":
                    clean = False  # busy: ignore all sound, including its own voice
                else:
                    if not clean:
                        catcher.reset()
                        clean = True
                    if catcher.heard_wake_word(frame):
                        clean = self._cut_short = False
                        self._catching = self._change("ready", "listening")
                # Falls slowly, so there is time to read it on screen.
                self._wake_match = max(catcher.score, self._wake_match * 0.97)
        except Exception as error:
            self._add("error", f"Hands-free listening stopped. {error}")
        finally:
            if self._catching or self._clicked:
                self._catching = self._clicked = False
                self._change("listening", "ready")
            self._wake_match = 0.0
            if self._wake_stop is stop:
                self._wake_state = "off"

    def _handle_caught(self, catcher: CommandCatcher) -> None:
        audio = catcher.audio() if catcher.has_command() else None
        certain = catcher.certain
        expect = "" if catcher.clicked else WAKE_PHRASE
        if self._change("listening", "thinking"):
            self._jobs.put(lambda: self._hear_caught(audio, certain, expect))

    def _hear_caught(self, audio, certain: bool, expect: str) -> None:
        heard = "" if audio is None else self._listener.transcribe(audio, expect)
        text = without_wake_word(heard)
        if not certain and not has_wake_word(heard):
            self._status = "ready"  # ordinary talk: never shown or sent
        elif text:
            self._answer(text)
        else:
            self._add("note", "I was listening, but heard no command.")
            self._status = "ready"

    # --- helpers ------------------------------------------------------------

    def _level(self) -> float:
        if self._wake_state == "on":  # also while waiting, to show the microphone works
            return self._wake_level if self._status in ("ready", "listening") else 0.0
        return self._listener.level if self._status == "listening" else 0.0

    def _change(self, before: str, after: str) -> bool:
        """Switch status only from the expected one, so a double click is harmless."""
        with self._lock:
            if self._status != before:
                return False
            self._status = after
            return True

    def _add(self, who: str, text: str) -> None:
        self._messages.append({"who": who, "text": text})


def open_window(brain, load_voice, load_wake) -> None:
    import webview

    # Gives the app its own taskbar button and icon instead of Python's.
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("VoiceAssistant")

    app = WindowApp(brain, load_voice, load_wake)
    brain.actions.confirm = app._confirm
    webview.create_window(
        "Adam",
        html=PAGE.read_text(encoding="utf-8"),
        js_api=app,
        width=1080,
        height=700,
        min_size=(760, 560),
        background_color="#050B12",
        text_select=True,
    )
    webview.start(icon=str(ICON))
