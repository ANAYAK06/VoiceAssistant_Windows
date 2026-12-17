"""The actions the assistant can do. Nothing outside this file touches the laptop.

Claude only chooses an action and its inputs. Every input is checked here,
so a misheard word or a wrong choice cannot reach other folders or programs.
"""

import os
import re
from collections.abc import Callable
from pathlib import Path

MAX_RESULTS = 10
SKIP_FOLDERS = {"node_modules", "__pycache__", "venv"}
_BAD_CHARACTERS = re.compile(r'[<>:"|?*\x00-\x1f]')
_RESERVED_NAMES = {"con", "prn", "aux", "nul"} | {
    f"{device}{number}" for device in ("com", "lpt") for number in range(1, 10)
}


class ActionError(Exception):
    """A problem the user should hear about, in plain words."""


def _start_program(target: str) -> None:
    os.startfile(target)  # Windows only


def _refuse(question: str) -> bool:
    return False


class Actions:
    def __init__(
        self,
        folders: dict[str, Path],
        apps: dict[str, str],
        start_program: Callable[[str], None] = _start_program,
        confirm: Callable[[str], bool] = _refuse,
    ):
        self.folders = folders
        self.apps = apps
        self._start_program = start_program
        # Asks the user, never Claude. Until one is connected, the answer is no.
        self.confirm = confirm
        self._handlers = {
            "create_folder": self.create_folder,
            "open_app": self.open_app,
            "find_file": self.find_file,
            "move_file": self.move_file,
        }

    def tools(self) -> list[dict]:
        """Describe the actions to Claude."""
        location = {"type": "string", "enum": sorted(self.folders)}
        return [
            {
                "name": "create_folder",
                "description": "Create a new folder. Use / in the name for a folder inside another.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "name": {"type": "string", "description": "e.g. Invoices or Invoices/December"},
                        "location": location,
                    },
                    "required": ["name", "location"],
                },
            },
            {
                "name": "open_app",
                "description": "Open an application on the laptop.",
                "input_schema": {
                    "type": "object",
                    "properties": {"app": {"type": "string", "enum": sorted(self.apps)}},
                    "required": ["app"],
                },
            },
            {
                "name": "find_file",
                "description": (
                    "Find files whose name contains every given word, newest first. "
                    "Leave out location to search all allowed folders."
                ),
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "words": {"type": "string", "description": "e.g. 'salary november' or '.pdf'"},
                        "location": location,
                    },
                    "required": ["words"],
                },
            },
            {
                "name": "move_file",
                "description": (
                    "Move one file. Use find_file first to get its full path, and if several "
                    "files match, ask the user which one. The app itself asks the user to "
                    "confirm, so call this without asking for permission. If the user "
                    "cancels, do not try again."
                ),
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string", "description": "Full path, exactly as find_file gave it"},
                        "location": {**location, "description": "Where to move it"},
                        "folder": {
                            "type": "string",
                            "description": "Optional existing folder inside location, e.g. Invoices/December",
                        },
                    },
                    "required": ["path", "location"],
                },
            },
        ]

    def run(self, name: str, inputs: dict) -> str:
        handler = self._handlers.get(name)
        if handler is None:
            raise ActionError(f"I don't have an action called {name}.")
        try:
            return handler(**inputs)
        except TypeError as error:
            raise ActionError(f"Wrong inputs for {name}: {error}") from error
        except OSError as error:
            raise ActionError(f"Windows refused: {error}") from error

    def create_folder(self, name: str, location: str) -> str:
        target = self._inside(location, name)
        if target.exists():
            return f"It already exists: {target}"
        target.mkdir(parents=True)
        return f"Created {target}"

    def open_app(self, app: str) -> str:
        target = self.apps.get(app.lower())
        if target is None:
            raise ActionError(f"{app} is not in apps.json, so I can't open it.")
        self._start_program(target)
        return f"Opened {app}"

    def find_file(self, words: str, location: str | None = None) -> str:
        wanted = words.lower().split()
        if not wanted:
            raise ActionError("Tell me at least one word from the file name.")
        roots = [self._folder(location)] if location else list(self.folders.values())

        found: dict[Path, float] = {}
        for root in roots:
            for folder, subfolders, files in os.walk(root):
                subfolders[:] = [
                    s for s in subfolders if s.lower() not in SKIP_FOLDERS and not s.startswith(".")
                ]
                for file in files:
                    if all(word in file.lower() for word in wanted):
                        path = Path(folder, file)
                        try:
                            found[path] = path.stat().st_mtime
                        except OSError:
                            continue  # deleted or locked while searching

        if not found:
            return f"No files found for '{words}'."
        newest = sorted(found, key=found.__getitem__, reverse=True)[:MAX_RESULTS]
        return f"Found {len(found)}, showing {len(newest)}:\n" + "\n".join(map(str, newest))

    def move_file(self, path: str, location: str, folder: str | None = None) -> str:
        source = self._existing_file(path)
        target_folder = self._inside(location, folder) if folder else self._folder(location)
        if not target_folder.is_dir():
            raise ActionError(f"The folder {target_folder} does not exist.")
        target = target_folder / source.name
        if target.exists():
            raise ActionError(f"There is already a file at {target}. I never overwrite files.")

        if not self.confirm(f"Move {source}\nto {target}"):
            return "The user cancelled. Nothing was moved."
        # Not shutil.move: it can overwrite. On Windows, rename fails if the target exists.
        source.rename(target)
        return f"Moved {source.name} to {target_folder}"

    def _existing_file(self, path: str) -> Path:
        """Return a real file inside the allowed folders, or refuse."""
        file = Path(os.path.normpath(path))
        roots = self.folders.values()
        # Compare the text first, so a path elsewhere (or on a network) is never touched.
        # Then compare the real location, which catches links that lead out.
        if (
            _BAD_CHARACTERS.search(file.name)
            or not any(file.is_relative_to(root) for root in roots)
            or not any(file.resolve().is_relative_to(root.resolve()) for root in roots)
        ):
            raise ActionError("That file is outside the places I'm allowed to use.")
        if file.is_symlink() or not file.is_file():
            raise ActionError(f"There is no file at {file}. I can only move single files.")
        return file

    def _folder(self, location: str) -> Path:
        try:
            return self.folders[location.lower()]
        except KeyError:
            raise ActionError(f"I can't work in '{location}'.") from None

    def _inside(self, location: str, name: str) -> Path:
        """Return the path of a folder inside an allowed one, or refuse."""
        root = self._folder(location)
        parts = [part.strip() for part in re.split(r"[\\/]", name)]
        for part in parts:
            if (
                not part
                or part.endswith(".")
                or _BAD_CHARACTERS.search(part)
                or part.split(".")[0].lower() in _RESERVED_NAMES
            ):
                raise ActionError(f"'{name}' is not a valid folder name.")
        target = root.joinpath(*parts)
        # Catches a shortcut or link that leads out of the allowed folder.
        if not target.resolve().is_relative_to(root.resolve()):
            raise ActionError("That folder is outside the places I'm allowed to use.")
        return target
