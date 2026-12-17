"""Start with:  python -m assistant          (voice)
              python -m assistant --text   (typing, no microphone)
              python -m assistant --window (app window, voice and typing)
"""

import argparse
import os
import sys

import anthropic
from dotenv import load_dotenv

from .actions import Actions
from .brain import Brain
from .config import PROJECT_DIR, allowed_apps, allowed_folders


def show_problem(message: str) -> None:
    """Started from a shortcut there is no terminal, so use a Windows message box."""
    if sys.stderr is None:
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, message, "Voice Assistant", 0x10)
    else:
        print(message, file=sys.stderr)


def ask_in_terminal(question: str) -> bool:
    """Typed even in voice mode, because a misheard yes could move the wrong file."""
    print(f"\n{question}")
    return input("Type y to confirm, anything else cancels: ").strip().lower() == "y"


def main() -> None:
    parser = argparse.ArgumentParser(prog="assistant")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--text", action="store_true", help="type commands instead of speaking")
    mode.add_argument("--window", action="store_true", help="open the app window")
    args = parser.parse_args()

    load_dotenv(PROJECT_DIR / ".env")
    if not os.getenv("ANTHROPIC_API_KEY"):
        show_problem("Add your ANTHROPIC_API_KEY to the .env file first (see README).")
        sys.exit(1)

    actions = Actions(allowed_folders(), allowed_apps(), confirm=ask_in_terminal)
    brain = Brain(anthropic.Anthropic(), actions, os.getenv("CLAUDE_MODEL", "claude-haiku-5-5"))

    def load_voice():
        from .voice import Listener, speak

        listener = Listener(
            os.getenv("WHISPER_MODEL", "small"),
            os.getenv("SPEECH_LANGUAGE") or None,
            hint=", ".join([*actions.apps, *actions.folders]),
        )
        return listener, speak

    if args.window:
        from .window import open_window

        # pythonw.exe has no terminal, and some libraries fail when printing to nothing.
        sys.stdout = sys.stdout or open(os.devnull, "w")
        sys.stderr = sys.stderr or open(os.devnull, "w")
        open_window(brain, load_voice)
        return

    listener, speak = (None, None) if args.text else load_voice()

    print("Ready. Type q to quit.")
    while True:
        typed = input("\nYou: " if args.text else "\nPress Enter to speak: ").strip()
        if typed.lower() in {"q", "quit", "exit"}:
            return
        # In voice mode you can still type a command instead of speaking.
        text = typed
        if listener and not typed:
            text = listener.listen()
            print(f"You said: {text or '(nothing heard)'}")
        if not text:
            continue

        try:
            answer = brain.ask(text)
        except anthropic.APIError as error:
            answer = "I couldn't reach Claude."
            print(f"  {error}")
        print(f"Assistant: {answer}")
        if speak:
            speak(answer)


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print("\nBye.")
