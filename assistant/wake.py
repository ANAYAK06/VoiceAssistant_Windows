"""Hands-free mode: wait for "Hey Adam", then cut out the command that follows.

Everything here runs on the laptop. Sound is kept only from about one second
before the wake word is recognised, which is the wake word itself.
"""

import queue
import re
import threading
from collections import deque
from collections.abc import Iterator
from pathlib import Path

import numpy as np

SAMPLE_RATE = 16_000
FRAME = 1280  # samples: 80 ms, the step the wake model works in
FRAMES_PER_SECOND = SAMPLE_RATE / FRAME


def _frames(seconds: float) -> int:
    return round(seconds * FRAMES_PER_SECOND)


WAKE_SCORE = 0.5  # certain
MAYBE_SCORE = 0.05  # possible: accepted only if Whisper also hears "Hey Adam"
WAKE_PHRASE = "Hey Adam"  # told to Whisper, which otherwise writes "pay Adam"
WAKE_MODEL = Path(__file__).with_name("hey_adam.onnx")
SPEECH_SCORE = 0.5
BEFORE = _frames(1.2)  # kept from before, so Whisper hears the whole wake word
MIN_SPEECH = _frames(0.3)  # more than the last sound of "Adam"
WAIT_FOR_SPEECH = _frames(5)
END_SILENCE = _frames(1)
END_SILENCE_UNSURE = _frames(2)  # the speech so far may be only the wake word
LONGEST = _frames(15)

# "Atom" sounds the same in many accents. "Hey madam" must not match.
_WAKE_WORDS = re.compile(r"^\W*(?P<hey>(hey|hi|hay)\W+)?(adam|addam|atom)\b\W*", re.IGNORECASE)


def without_wake_word(text: str) -> str:
    return _WAKE_WORDS.sub("", text).strip()


def has_wake_word(text: str) -> bool:
    """The "Hey" is needed, because Adam is also a person's name."""
    match = _WAKE_WORDS.match(text)
    return match is not None and match["hey"] is not None


class CommandCatcher:
    """Takes sound frame by frame. Has no microphone, so it is easy to test."""

    def __init__(self, models):
        self._models = models
        self.reset()

    def reset(self) -> None:
        """Forget all sound, so old words cannot trigger anything."""
        self._models.reset()
        self._recent: deque = deque(maxlen=BEFORE)
        self._command: list[np.ndarray] = []
        self._speech = self._silence = 0
        self.clicked = False  # started by a click, so there is no wake word in it
        self.certain = False  # False: the text must still be checked for "Hey Adam"
        self.score = 0.0  # how much the last frame sounded like the wake word

    def start_now(self) -> None:
        """Begin a command without the wake word, because the user clicked."""
        self.reset()
        self.clicked = self.certain = True

    def heard_wake_word(self, frame: np.ndarray) -> bool:
        self._recent.append(frame)
        self.score = self._models.wake_score(frame)
        if self.score < MAYBE_SCORE:
            return False
        self.certain = self.score >= WAKE_SCORE
        self._command = list(self._recent)
        return True

    def command_finished(self, frame: np.ndarray) -> bool:
        """Add a frame to the command. True when the speaker has stopped."""
        self._command.append(frame)
        # The score keeps rising for a few frames after the first possible match.
        self.score = self._models.wake_score(frame)
        if not self.certain and self.score >= WAKE_SCORE:
            self.certain = True
            self._speech = 0  # that was still the wake word, not the command
        if self._models.speech_score(frame) >= SPEECH_SCORE:
            self._speech += 1
            self._silence = 0
        else:
            self._silence += 1
        end_silence = END_SILENCE if self.certain else END_SILENCE_UNSURE
        patience = end_silence if self.has_command() else WAIT_FOR_SPEECH
        return self._silence >= patience or len(self._command) >= LONGEST

    def has_command(self) -> bool:
        return self._speech >= MIN_SPEECH

    def audio(self) -> np.ndarray:
        """Return the command in the format Whisper expects."""
        return np.concatenate(self._command).astype(np.float32) / 32768


class WakeModels:
    """Our own "Hey Adam" model, and the speech detector that comes with openWakeWord."""

    def __init__(self):
        from livekit.wakeword import WakeWordModel
        from openwakeword.utils import download_models
        from openwakeword.vad import VAD

        # Only the first time. No name matches "none", so it gets just the speech detector
        # and two small helper files, not every wake word.
        download_models(["none"])
        self._wake = WakeWordModel(models=[str(WAKE_MODEL)])
        self._vad = VAD()

    def wake_score(self, frame: np.ndarray) -> float:
        return float(max(self._wake.predict(frame).values()))

    def speech_score(self, frame: np.ndarray) -> float:
        return float(self._vad.predict(frame, frame_size=FRAME // 2))

    def reset(self) -> None:
        self._wake.reset()
        self._vad.reset_states()


def microphone(stop: threading.Event) -> Iterator[np.ndarray]:
    """Yield 80 ms frames until `stop` is set. The microphone is then closed."""
    import sounddevice as sd

    frames: queue.Queue = queue.Queue()

    def keep(data, _frames, _time, _status):
        frames.put(data[:, 0].copy())

    with sd.InputStream(
        samplerate=SAMPLE_RATE, channels=1, dtype="int16", blocksize=FRAME, callback=keep
    ):
        while not stop.is_set():
            try:
                yield frames.get(timeout=0.5)
            except queue.Empty:
                continue
