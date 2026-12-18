"""User settings and files. Kept in %LOCALAPPDATA%\\Midway so an installed copy can write them."""
import json
import os
from pathlib import Path

DATA = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "Midway"
FILE = DATA / "settings.json"
DEFAULTS = {
    "hotkeys": {"start": "F8", "mark_corner": "F6", "learn_boxes": "F5", "stop_hide": "F7"},
    "pictures_in_recordings": False,
}
# Action numbers used by the app for each hotkey.
ACTIONS = {"learn_boxes": 5, "mark_corner": 6, "stop_hide": 7, "start": 8}
MODIFIERS = {"alt": 0x1, "ctrl": 0x2, "shift": 0x4, "win": 0x8}
NAMED = {"insert": 0x2D, "delete": 0x2E, "home": 0x24, "end": 0x23, "pageup": 0x21,
         "pagedown": 0x22, "pause": 0x13, "scrolllock": 0x91}
NAMED.update({f"numpad{n}": 0x60+n for n in range(10)})


def load(path=FILE):
    """Settings merged over the defaults, plus a message if the file could not be used.
    Writes the defaults on first run so there is a file to edit."""
    settings = json.loads(json.dumps(DEFAULTS))
    try:
        user = json.loads(path.read_text(encoding="utf-8"))
        keys = user.get("hotkeys", {})
        settings["hotkeys"].update({k: str(v) for k, v in keys.items() if k in DEFAULTS["hotkeys"]})
        settings["pictures_in_recordings"] = bool(user.get("pictures_in_recordings", False))
        hotkeys(settings)
    except FileNotFoundError:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(DEFAULTS, indent=2), encoding="utf-8")
    except (ValueError, AttributeError, TypeError) as exc:
        return json.loads(json.dumps(DEFAULTS)), f"settings.json not used: {exc}"
    return settings, ""


def parse_key(text):
    """'Ctrl+Shift+F8' -> (modifier flags, virtual-key code) for RegisterHotKey."""
    *mods, key = [part.strip().lower() for part in text.split("+")]
    flags = 0
    for mod in mods:
        if mod not in MODIFIERS:
            raise ValueError(f"unknown modifier '{mod}' in '{text}'")
        flags |= MODIFIERS[mod]
    if key[:1] == "f" and key[1:].isdigit() and 1 <= int(key[1:]) <= 24:
        return flags, 0x6F+int(key[1:])
    if len(key) == 1 and key.isascii() and key.isalnum():
        return flags, ord(key.upper())
    if key in NAMED:
        return flags, NAMED[key]
    raise ValueError(f"unknown key '{key}' in '{text}'")


def hotkeys(settings):
    """{action number: (modifiers, virtual key)}; refuses two actions on one key."""
    keys = {ACTIONS[name]: parse_key(text) for name, text in settings["hotkeys"].items()}
    if len(set(keys.values())) < len(keys):
        raise ValueError("two actions share one hotkey")
    return keys


def names(settings):
    """{action number: key as written in the settings}, for on-screen help."""
    return {ACTIONS[name]: text for name, text in settings["hotkeys"].items()}
