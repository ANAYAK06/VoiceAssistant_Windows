"""Hands-free mode, with fake models and a fake microphone.

A frame filled with 1 is the wake word, 2 is speech, 0 is silence and 3 is
something that only might be the wake word.
"""

import queue
import time

import numpy as np
import pytest

from assistant.wake import BEFORE, END_SILENCE, END_SILENCE_UNSURE, FRAME, LONGEST, WAIT_FOR_SPEECH, CommandCatcher, has_wake_word, without_wake_word
from assistant.window import WindowApp

WAKE, SPEECH, SILENCE, MAYBE = 1, 2, 0, 3


def frame(kind):
    return np.full(FRAME, kind, dtype=np.int16)


class FakeModels:
    resets = 0

    def wake_score(self, sound):
        return {WAKE: 0.9, MAYBE: 0.2}.get(int(sound[0]), 0.0)

    def speech_score(self, sound):
        return 0.9 if sound[0] == SPEECH else 0.0

    def reset(self):
        self.resets += 1


def frames_until_finished(catcher, kinds):
    for count, kind in enumerate(kinds, start=1):
        if catcher.command_finished(frame(kind)):
            return count
    return None


@pytest.fixture
def catcher():
    return CommandCatcher(FakeModels())


def test_speech_without_the_wake_word_is_ignored_and_thrown_away(catcher):
    for _ in range(BEFORE * 3):
        assert catcher.heard_wake_word(frame(SPEECH)) is False
    assert len(catcher._recent) == BEFORE
    assert catcher.heard_wake_word(frame(WAKE)) is True
    assert len(catcher.audio()) == BEFORE * FRAME


def test_command_ends_after_silence(catcher):
    catcher.heard_wake_word(frame(WAKE))
    kinds = [SILENCE] * 10 + [SPEECH] * 10 + [SILENCE] * 100
    assert frames_until_finished(catcher, kinds) == 20 + END_SILENCE
    assert catcher.has_command()


def test_wake_word_alone_gives_up(catcher):
    catcher.heard_wake_word(frame(WAKE))
    assert frames_until_finished(catcher, [SILENCE] * 1000) == WAIT_FOR_SPEECH
    assert not catcher.has_command()


def test_a_possible_match_becomes_certain_when_the_score_rises(catcher):
    assert catcher.heard_wake_word(frame(MAYBE)) is True
    assert not catcher.certain
    catcher.command_finished(frame(WAKE))
    assert catcher.certain


def test_speech_before_the_match_is_certain_is_not_the_command(catcher):
    catcher.heard_wake_word(frame(MAYBE))
    for kind in [*[SPEECH] * 10, WAKE]:
        catcher.command_finished(frame(kind))
    assert not catcher.has_command()


def test_a_pause_after_a_weak_wake_word_does_not_end_the_command(catcher):
    catcher.heard_wake_word(frame(MAYBE))
    end_of_wake_word = [SPEECH] * 5
    kinds = [*end_of_wake_word, *[SILENCE] * (END_SILENCE + 5), *[SPEECH] * 10, *[SILENCE] * 100]
    assert frames_until_finished(catcher, kinds) == 5 + END_SILENCE + 5 + 10 + END_SILENCE_UNSURE


def test_a_command_straight_after_the_wake_word_is_kept(catcher):
    """The real wake score stays high for about 0.7 seconds after the word."""
    catcher.heard_wake_word(frame(WAKE))
    catcher._models.wake_score = lambda sound: 0.9
    for _ in range(5):
        catcher.command_finished(frame(SPEECH))
    assert catcher.has_command()


def test_endless_speech_is_cut(catcher):
    catcher.heard_wake_word(frame(WAKE))
    assert frames_until_finished(catcher, [SPEECH] * 1000) <= LONGEST


@pytest.mark.parametrize(
    "heard, command",
    [
        ("Hey Adam, open calculator", "open calculator"),
        ("Adam. Open Excel.", "Open Excel."),
        ("Hey Adam!", ""),
        ("Hey Atom, open Excel", "open Excel"),
        ("open the Adam folder", "open the Adam folder"),
    ],
)
def test_wake_word_is_removed(heard, command):
    assert without_wake_word(heard) == command


def test_wake_word_must_come_first():
    assert has_wake_word("Hey Adam, open notepad")
    assert not has_wake_word("open the Adam folder")
    assert not has_wake_word("Adam, open notepad")  # a person called Adam
    assert not has_wake_word("Hey madam, open notepad")
    assert not has_wake_word("Hey Jarvis, open notepad")


# --- in the window -----------------------------------------------------------


class FakeBrain:
    def __init__(self):
        self.asked = []

    def ask(self, text, report=print):
        self.asked.append(text)
        return "Done."


class FakeListener:
    level = 0.0
    heard = "Hey Adam, open notepad"
    transcribed = 0

    def transcribe(self, audio, expect=""):
        self.transcribed += 1
        self.expected = expect
        return self.heard


@pytest.fixture
def room():
    """An app with hands-free on, and a function that plays sound to it."""
    sound = queue.Queue()

    def microphone(stop):
        while not stop.is_set():
            try:
                yield sound.get(timeout=0.02)
            except queue.Empty:
                continue

    brain = FakeBrain()
    app = WindowApp(brain, lambda: (FakeListener(), lambda text: None), lambda: (FakeModels(), microphone))
    app._jobs.join()

    def play(*kinds):
        for kind in kinds:
            sound.put(frame(kind))

    yield app, brain, play
    app._wake_stop.set()


def wait_until(check):
    for _ in range(300):
        if check():
            return
        time.sleep(0.01)
    raise AssertionError("it did not happen in time")


def test_hands_free_is_off_until_turned_on(room):
    app, brain, play = room
    play(WAKE, *[SPEECH] * 10, *[SILENCE] * 20)
    time.sleep(0.1)
    assert app.poll(0)["wake"] == "off"
    assert brain.asked == []


def test_wake_word_runs_the_command(room):
    app, brain, play = room
    app.toggle_wake()
    play(SILENCE, WAKE, *[SPEECH] * 10, *[SILENCE] * END_SILENCE)
    wait_until(lambda: brain.asked == ["open notepad"])


COMMAND = [*[SPEECH] * 10, *[SILENCE] * END_SILENCE]
UNSURE_COMMAND = [*[SPEECH] * 10, *[SILENCE] * END_SILENCE_UNSURE]


def test_weak_wake_word_runs_the_command_if_whisper_agrees(room):
    app, brain, play = room
    app.toggle_wake()
    play(MAYBE, *UNSURE_COMMAND)
    wait_until(lambda: brain.asked == ["open notepad"])
    assert app._listener.expected == "Hey Adam"  # without it Whisper writes "pay Adam"


def test_weak_wake_word_is_ignored_if_whisper_disagrees(room):
    app, brain, play = room
    app._listener.heard = "we should open the window"
    app.toggle_wake()
    play(MAYBE, *UNSURE_COMMAND)
    wait_until(lambda: app._listener.transcribed and app.poll(0)["status"] == "ready")
    assert brain.asked == []
    assert app.poll(0)["messages"] == []


def test_one_click_is_enough_when_hands_free_is_on(room):
    app, brain, play = room
    app._listener.heard = "open notepad"
    app.toggle_wake()
    play(SILENCE)
    wait_until(lambda: app.poll(0)["wake"] == "on")
    app.toggle_mic()
    play(*COMMAND)
    wait_until(lambda: brain.asked == ["open notepad"])
    assert app._listener.expected == ""  # no wake word after a click


def test_turning_off_right_after_a_click_returns_to_ready(room):
    app, brain, play = room
    app.toggle_wake()
    play(SILENCE)
    wait_until(lambda: app.poll(0)["wake"] == "on")
    app.toggle_mic()
    app.toggle_wake()
    wait_until(lambda: app.poll(0)["status"] == "ready")
    assert brain.asked == []


def test_wake_word_alone_sends_nothing(room):
    app, brain, play = room
    app.toggle_wake()
    play(WAKE, *[SILENCE] * WAIT_FOR_SPEECH)
    wait_until(lambda: app.poll(0)["messages"])
    assert "no command" in app.poll(0)["messages"][0]["text"]
    assert brain.asked == []


def test_wake_word_cannot_interrupt_or_answer_a_move_question(room):
    app, brain, play = room
    app.toggle_wake()
    answers = []
    app._jobs.put(lambda: answers.append(app._confirm("Move a to b")))
    wait_until(lambda: app.poll(0)["question"])
    play(WAKE, *[SPEECH] * 10, *[SILENCE] * 20)
    time.sleep(0.1)
    assert app.poll(0)["status"] == "confirm"
    assert answers == []
    assert brain.asked == []
    app.answer_question(app.poll(0)["question"]["id"], False)


def test_turning_off_while_listening_discards_the_command(room):
    app, brain, play = room
    app.toggle_wake()
    play(WAKE, SPEECH)
    wait_until(lambda: app.poll(0)["status"] == "listening")
    app.toggle_wake()
    wait_until(lambda: app.poll(0)["status"] == "ready")
    assert app.poll(0)["wake"] == "off"
    assert brain.asked == []


def test_click_ends_the_command_early(room):
    app, brain, play = room
    app.toggle_wake()
    play(WAKE, *[SPEECH] * 10)
    wait_until(lambda: app.poll(0)["status"] == "listening")
    time.sleep(0.1)
    app.toggle_mic()
    play(SPEECH)
    wait_until(lambda: brain.asked == ["open notepad"])


def test_microphone_failure_is_shown():
    def broken():
        raise OSError("no microphone")

    app = WindowApp(FakeBrain(), lambda: (FakeListener(), lambda text: None), broken)
    app._jobs.join()
    app.toggle_wake()
    wait_until(lambda: app.poll(0)["messages"])
    wait_until(lambda: app.poll(0)["wake"] == "off")
    assert "no microphone" in app.poll(0)["messages"][0]["text"]
