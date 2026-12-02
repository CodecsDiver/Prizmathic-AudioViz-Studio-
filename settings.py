"""Saves and loads everything Prizmathic remembers: theme, slider layouts, routes, slices, songs, mixer.

Stored as one JSON file in the system's config folder
(on Linux: ~/.config/abs0lute zer0/Prizmathic/settings.json).
"""

import copy
import json
from pathlib import Path

from PySide6.QtCore import QStandardPaths

from code_editor import DEFAULT_SYNTAX_COLORS
from routing import DEFAULT_SLICES

DEFAULT_THEME = {
    "gradientTop": "#dab39a",
    "gradientMiddle": "#ab7f86",
    "gradientBottom": "#65506a",
    "orbWarm": "#edcba8",
    "orbCool": "#b39ac0",
    "glassTint": "#3a2a2f40",
    "glassBorder": "#58ffebdc",
    "textPrimary": "#fff1e9",
    "textSecondary": "#e2cbc5",
    "accent": "#d9a48f",
    "accentText": "#2a1a20",
    "fieldBackground": "#40261a22",
    "stageBackground": "#0c0810",
    "blur": 0.9,
}

DEFAULT_SETTINGS = {
    "theme": DEFAULT_THEME,
    "layouts": {},           # visualizer path -> {"slots": [...], "routes": [...], "ranges": {...}}
    "slices": DEFAULT_SLICES,
    "songs": [],             # song file paths
    "recentVisualizers": [],
    "lastVisualizer": "",
    "lastSong": "",
    "volume": 0.8,
    "balance": 0.0,
    "eqGains": [0.0, 0.0, 0.0, 0.0, 0.0],
    "syntaxColors": DEFAULT_SYNTAX_COLORS,  # code sidebar highlight colors
    "syncOffsetMs": 0,       # + shows visuals earlier, - later (match your speakers)
}


def config_folder():
    """The folder for settings.json."""
    return Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppConfigLocation))


def migrate_old_folders(old_application_name="Prismatic"):
    """First launch after the rename: copy settings, theme, and bakes from the old app-name folders."""
    import shutil
    for new_folder in (config_folder(), data_folder()):
        old_folder = new_folder.with_name(old_application_name)
        if old_folder.is_dir() and not new_folder.exists():
            shutil.copytree(old_folder, new_folder)


def data_folder():
    """The folder for bigger generated files, like song bakes."""
    return Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation))


class SettingsStore:
    """Holds settings in memory and writes them to disk on save()."""

    def __init__(self):
        self.file_path = config_folder() / "settings.json"
        self.values = copy.deepcopy(DEFAULT_SETTINGS)
        try:
            saved_values = json.loads(self.file_path.read_text(encoding="utf-8"))
            self.values.update(saved_values)
            # New theme keys added in later versions fall back to defaults
            self.values["theme"] = {**DEFAULT_THEME, **saved_values.get("theme", {})}
            self.values["syntaxColors"] = {**DEFAULT_SYNTAX_COLORS, **saved_values.get("syntaxColors", {})}
        except (OSError, ValueError):
            pass  # first run or unreadable file: keep defaults

    def get(self, key):
        return self.values.get(key, copy.deepcopy(DEFAULT_SETTINGS.get(key)))

    def set(self, key, value):
        self.values[key] = value

    def save(self):
        """Write everything to settings.json."""
        self.file_path.parent.mkdir(parents=True, exist_ok=True)
        temporary_path = self.file_path.with_suffix(".tmp")
        temporary_path.write_text(json.dumps(self.values, indent=2), encoding="utf-8")
        temporary_path.replace(self.file_path)  # replace in one step so a crash can't leave half a file
