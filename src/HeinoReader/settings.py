"""Persistent user settings, stored in the XDG config directory.

The file lives at ``$XDG_CONFIG_HOME/heino-reader/settings.ini`` (usually
``~/.config/heino-reader/settings.ini``). ``HEINO_READER_CONFIG_DIR``
overrides the directory, which the test suite uses to stay isolated.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from PySide6.QtCore import QSettings, QStandardPaths

RENDERER_KEY = "view/renderer"
SCALE_KEY = "view/scale"
LINE_NUMBERS_KEY = "view/line_numbers"
REMOTE_IMAGES_KEY = "view/remote_images"
WRAP_CODE_KEY = "view/wrap_code"


def config_dir() -> Path:
    """Directory that holds Heino Reader's settings file."""
    override = os.environ.get("HEINO_READER_CONFIG_DIR")
    if override:
        return Path(override)
    base = QStandardPaths.writableLocation(
        QStandardPaths.StandardLocation.GenericConfigLocation
    )
    return Path(base or Path.home() / ".config") / "heino-reader"


class Settings:
    """Typed access to the INI settings file."""

    def __init__(self, path: Path | None = None) -> None:
        if path is None:
            path = config_dir() / "settings.ini"
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            # Settings are a convenience; an unwritable config directory must
            # not keep the app from starting. QSettings then reads nothing
            # and writes nowhere, so the session runs on the defaults.
            print(
                f"heino-reader: settings unavailable at {path}: {error}",
                file=sys.stderr,
            )
        self.path = path
        self._settings = QSettings(str(path), QSettings.Format.IniFormat)

    def get_string(self, key: str, default: str = "") -> str:
        return str(self._settings.value(key, default))

    def set_string(self, key: str, value: str) -> None:
        self._settings.setValue(key, value)
        self._settings.sync()

    def get_bool(self, key: str, default: bool = False) -> bool:
        value = self._settings.value(key, "true" if default else "false")
        return str(value).lower() in ("1", "true", "yes", "on")

    def get_int(self, key: str, default: int = 0) -> int:
        """Return a stored integer, or ``default`` when the file is broken."""
        try:
            return int(self._settings.value(key, default))
        except (TypeError, ValueError):
            return default

    def get_string_list(self, key: str) -> list[str]:
        """Return a stored list of strings; a single value counts as one."""
        value = self._settings.value(key, [])
        if isinstance(value, str):
            return [value] if value else []
        return [str(item) for item in value]

    def set_string_list(self, key: str, values: list[str]) -> None:
        self._settings.setValue(key, values)
        self._settings.sync()

    def get_float(self, key: str, default: float = 0.0) -> float:
        """Return a stored number, or ``default`` when the file is broken."""
        try:
            return float(self._settings.value(key, default))
        except (TypeError, ValueError):
            return default

    def set_bool(self, key: str, value: bool) -> None:
        self._settings.setValue(key, "true" if value else "false")
        self._settings.sync()
