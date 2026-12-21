"""Microphone to text, and text to speech. Both run on the laptop."""

import numpy as np
import pyttsx3
import sounddevice as sd
from faster_whisper import WhisperModel

SAMPLE_RATE = 16_000  # what Whisper expects


class Listener:
    def __init__(self, model_size: str, language: str | None, hint: str):
        print(f"Loading speech model '{model_size}' (the first run downloads it)...")
        options = {"device": "cpu", "compute_type": "int8"}
        try:  # the copy on this laptop: no waiting for an online check
            self._model = WhisperModel(model_size, local_files_only=True, **options)
        except (FileNotFoundError, RuntimeError):  # missing, or only partly downloaded
            self._model = WhisperModel(model_size, **options)
        self._language = language
        self._hint = hint  # app names etc., so Whisper spells them correctly
        self._chunks: list[np.ndarray] = []
        self._stream = None
        self.level = 0.0  # how loud the microphone is now, 0 to 1

    def start(self) -> None:
        """Begin recording."""
        self._chunks = []
        self._stream = sd.InputStream(
            samplerate=SAMPLE_RATE, channels=1, dtype="float32", callback=self._keep
        )
        self._stream.start()

    def stop(self) -> str:
        """End the recording and return the words."""
        stream, self._stream = self._stream, None
        if stream is None:
            return ""
        stream.close()
        self.level = 0.0
        if not self._chunks:
            return ""
        return self.transcribe(np.concatenate(self._chunks).flatten())

    def listen(self) -> str:
        """Record between two presses of Enter and return the words."""
        self.start()
        input("Listening... press Enter when you finish. ")
        return self.stop()

    def _keep(self, data, _frames, _time, _status) -> None:
        self._chunks.append(data.copy())
        self.level = float(np.sqrt(np.mean(data**2)))

    def transcribe(self, audio: np.ndarray, expect: str = "") -> str:
        """`expect` is a phrase that is probably in the sound, so it is spelled correctly."""
        hint = ", ".join(part for part in (expect, self._hint) if part)
        segments, _ = self._model.transcribe(
            audio, language=self._language, initial_prompt=hint, vad_filter=True
        )
        return " ".join(segment.text.strip() for segment in segments).strip()


def speak(text: str) -> None:
    # A new engine each time: reusing one can go silent after the first reply.
    engine = pyttsx3.init()
    engine.say(text)
    engine.runAndWait()
    engine.stop()
