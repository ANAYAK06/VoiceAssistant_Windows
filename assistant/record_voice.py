"""Guided recording of the owner's voice, kept only on this laptop.

Saves several "Hey Adam" clips and some ordinary talk as WAV files, and shows
how loud each clip is and how well it matches the wake word.
"""

import threading
import wave
from collections.abc import Callable
from pathlib import Path

import numpy as np

from .wake import FRAME, MAYBE_SCORE, SAMPLE_RATE, WAKE_PHRASE, _frames

WAKE_CLIPS = 10
WAKE_SECONDS = 3
TALK_SECONDS = 30
QUIET = 150  # loudest 80 ms; sound values go up to 32767


def record(microphone, seconds: float, started: Callable[[], None]) -> np.ndarray:
    """Record for `seconds`. `started` is called once sound really arrives."""
    stop = threading.Event()
    frames: list[np.ndarray] = []
    for frame in microphone(stop):
        if not frames:
            started()
        frames.append(frame)
        if len(frames) >= _frames(seconds):
            stop.set()
            break
    return np.concatenate(frames)


def loudness(sound: np.ndarray) -> float:
    """Return the loudness of the loudest 80 ms."""
    blocks = sound.reshape(-1, FRAME).astype(float)
    return float(np.sqrt((blocks**2).mean(axis=1)).max())


def wake_match(models, sound: np.ndarray) -> float:
    models.reset()
    # The model gives no score for its first frames, so start with a second of silence.
    padded = np.concatenate([np.zeros(_frames(1) * FRAME, np.int16), sound])
    return max(models.wake_score(frame) for frame in padded.reshape(-1, FRAME))


def save(path: Path, sound: np.ndarray) -> None:
    with wave.open(str(path), "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)  # bytes: 16-bit sound
        file.setframerate(SAMPLE_RATE)
        file.writeframes(sound.tobytes())


def record_voice(folder: Path, models, microphone, ask=input, show=print) -> None:
    """Record every clip. New clips replace old ones with the same name."""
    folder.mkdir(exist_ok=True)
    quiet = matched = 0

    def speak_now():
        show("  Speak now...")

    for number in range(1, WAKE_CLIPS + 1):
        ask(f'\n{number} of {WAKE_CLIPS}: press Enter, then say "{WAKE_PHRASE}" once. ')
        sound = record(microphone, WAKE_SECONDS, speak_now)
        save(folder / f"wake_{number:02}.wav", sound)
        loud, match = loudness(sound), wake_match(models, sound)
        quiet += loud < QUIET
        matched += match >= MAYBE_SCORE
        show(f"  Saved. Loudness {loud:.0f}{' (too quiet)' if loud < QUIET else ''}, match {match:.0%}")

    ask(f'\nLast one: press Enter, then talk about anything for {TALK_SECONDS} seconds, without "{WAKE_PHRASE}". ')
    save(folder / "talk.wav", record(microphone, TALK_SECONDS, speak_now))

    show(f"\nDone. {matched} of {WAKE_CLIPS} matched, {quiet} of {WAKE_CLIPS} were too quiet.")
    show(f"Your recordings are in {folder}. Delete that folder to remove them.")
