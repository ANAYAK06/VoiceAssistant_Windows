"""Voice recording, with a fake microphone and a temporary folder."""

import wave

import numpy as np
import pytest

from assistant import record_voice as rv
from assistant.wake import FRAME


class FakeModels:
    def reset(self):
        pass

    def wake_score(self, frame):
        return 0.6 if frame[0] else 0.0


def microphone_playing(level):
    def microphone(stop):
        while not stop.is_set():
            yield np.full(FRAME, level, np.int16)

    return microphone


def run(folder, level):
    shown = []
    rv.record_voice(folder, FakeModels(), microphone_playing(level), ask=shown.append, show=shown.append)
    return "\n".join(shown)


def test_saves_all_clips_as_16_khz_mono(tmp_path):
    text = run(tmp_path / "my_voice", 1000)
    files = sorted(path.name for path in (tmp_path / "my_voice").iterdir())
    assert files == ["talk.wav", *[f"wake_{n:02}.wav" for n in range(1, rv.WAKE_CLIPS + 1)]]
    with wave.open(str(tmp_path / "my_voice" / "wake_01.wav")) as file:
        assert (file.getframerate(), file.getnchannels(), file.getsampwidth()) == (16000, 1, 2)
        assert file.getnframes() / 16000 == pytest.approx(rv.WAKE_SECONDS, abs=0.1)
        assert np.frombuffer(file.readframes(5), np.int16).tolist() == [1000] * 5
    assert "match 60%" in text
    assert "10 of 10 matched, 0 of 10 were too quiet" in text


def test_a_quiet_microphone_is_reported(tmp_path):
    assert "0 of 10 matched, 10 of 10 were too quiet" in run(tmp_path, 0)
