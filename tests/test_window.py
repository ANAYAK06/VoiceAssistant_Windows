"""The window's logic, with a fake brain, microphone and speaker. No real window opens."""

import time

import pytest

from assistant.window import WindowApp


class FakeBrain:
    def __init__(self):
        self.asked = []

    def ask(self, text, report=print):
        self.asked.append(text)
        if text == "fail":
            raise RuntimeError("network")
        report("  [open_app] Opened notepad")
        return "Done."


class FakeListener:
    level = 0.5

    def __init__(self, heard="open notepad"):
        self.heard = heard
        self.started = 0

    def start(self):
        self.started += 1

    def stop(self):
        return self.heard


def make_app(listener=None, spoken=None):
    brain = FakeBrain()
    speak = (spoken if spoken is not None else []).append
    app = WindowApp(brain, lambda: (listener or FakeListener(), speak))
    app._jobs.join()  # wait until the background thread is idle
    return app, brain


def said(app):
    return [(m["who"], m["text"]) for m in app.poll(0)["messages"]]


def test_typed_command_shows_action_and_speaks_the_answer():
    spoken = []
    app, _ = make_app(spoken=spoken)
    assert app.send("  open notepad ") is True
    app._jobs.join()
    assert said(app) == [
        ("you", "open notepad"),
        ("action", "[open_app] Opened notepad"),
        ("assistant", "Done."),
    ]
    assert spoken == ["Done."]
    assert app.poll(0)["status"] == "ready"
    assert [m["text"] for m in app.poll(2)["messages"]] == ["Done."]


def test_spoken_command_is_answered():
    listener = FakeListener()
    app, brain = make_app(listener)
    app.toggle_mic()
    app._jobs.join()
    assert app.poll(0)["status"] == "listening"
    assert app.poll(0)["level"] == 0.5
    app.toggle_mic()
    app._jobs.join()
    assert listener.started == 1
    assert brain.asked == ["open notepad"]


def test_silence_is_not_sent_to_claude():
    app, brain = make_app(FakeListener(heard=""))
    app.toggle_mic()
    app.toggle_mic()
    app._jobs.join()
    assert brain.asked == []
    assert app.poll(0)["status"] == "ready"


@pytest.mark.parametrize("text", ["", "   "])
def test_empty_command_is_refused(text):
    app, brain = make_app()
    assert app.send(text) is False
    assert brain.asked == []


def test_command_is_refused_while_listening():
    app, brain = make_app()
    app.toggle_mic()
    assert app.send("open notepad") is False
    app._jobs.join()
    assert brain.asked == []


def test_mute_stops_spoken_replies():
    spoken = []
    app, _ = make_app(spoken=spoken)
    app.toggle_mute()
    app.send("open notepad")
    app._jobs.join()
    assert spoken == []


def test_failure_is_shown_and_the_window_keeps_working():
    app, _ = make_app()
    app.send("fail")
    app._jobs.join()
    assert said(app)[-1] == ("error", "Something went wrong: network")
    assert app.send("open notepad") is True


def test_typing_works_without_a_microphone():
    def no_voice():
        raise OSError("no microphone")

    app = WindowApp(FakeBrain(), no_voice)
    app._jobs.join()
    app.toggle_mic()  # ignored
    assert app.poll(0)["voice"] is False
    assert app.send("open notepad") is True
    app._jobs.join()
    assert said(app)[-1] == ("assistant", "Done.")


@pytest.mark.parametrize("clicked, expected", [(True, True), (False, False), ("yes", False)])
def test_move_waits_for_the_button(clicked, expected):
    app, _ = make_app()
    answers = []
    app._jobs.put(lambda: answers.append(app._confirm("Move a to b")))
    question = wait_for_question(app)
    assert question["text"] == "Move a to b"
    assert app.poll(0)["status"] == "confirm"
    assert app.send("yes") is False  # typing or speaking cannot confirm
    app.answer_question(question["id"] + 1, True)  # a click meant for another question
    assert answers == []
    app.answer_question(question["id"], clicked)
    app._jobs.join()
    assert answers == [expected]


def test_second_click_does_not_answer_the_next_question():
    app, _ = make_app()
    answers = []
    for _ in range(2):
        app._jobs.put(lambda: answers.append(app._confirm("Move a to b")))
    first = wait_for_question(app)
    app.answer_question(first["id"], True)
    app.answer_question(first["id"], True)
    second = wait_for_question(app)
    assert second["id"] != first["id"]
    app.answer_question(second["id"], False)
    app._jobs.join()
    assert answers == [True, False]


def wait_for_question(app):
    for _ in range(200):
        if question := app.poll(0)["question"]:
            return question
        time.sleep(0.01)
    raise AssertionError("no question appeared")
