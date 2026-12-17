"""Settings: which folders and apps the assistant may touch."""

import json
import os
import sys
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
APPS_FILE = PROJECT_DIR / "apps.json"

# Registry names Windows uses for the folders we allow. Reading them matters
# because OneDrive often moves Desktop and Documents away from C:\Users\<you>.
_WINDOWS_FOLDER_KEYS = {
    "desktop": "Desktop",
    "documents": "Personal",
    "downloads": "{374DE290-123F-4565-9164-39C4925E467B}",
}


def allowed_folders() -> dict[str, Path]:
    """Return the only folders the assistant can work in."""
    folders = {name: Path.home() / name.capitalize() for name in _WINDOWS_FOLDER_KEYS}
    if sys.platform == "win32":
        import winreg

        key_path = r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
            for name, value_name in _WINDOWS_FOLDER_KEYS.items():
                try:
                    value, _ = winreg.QueryValueEx(key, value_name)
                except FileNotFoundError:
                    continue
                folders[name] = Path(os.path.expandvars(value))
    return folders


def allowed_apps(path: Path = APPS_FILE) -> dict[str, str]:
    """Return {spoken name: program to start} from apps.json."""
    apps = json.loads(path.read_text(encoding="utf-8"))
    return {name.lower(): target for name, target in apps.items()}
