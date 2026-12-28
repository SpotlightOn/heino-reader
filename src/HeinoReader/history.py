"""Recently opened files: persistence and the File -> Open Recent menu.

The list lives in the settings file, so it survives a restart, and the menu
is rebuilt whenever it changes. On a first run there is no list yet; the menu
then shows one disabled entry instead of an empty submenu.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path

from PySide6.QtGui import QAction
from PySide6.QtWidgets import QMenu, QWidget

from .settings import Settings

FILES_KEY = "history/files"
LIMIT_KEY = "history/limit"
# Fixed until the settings dialog can override it through LIMIT_KEY.
DEFAULT_LIMIT = 4


def _absolute(path: Path) -> Path:
    """Normalize for comparison: absolute, no ``.``/``..`` parts.

    Symlinks are kept, so the stored path stays the one the user picked.
    """
    return Path(os.path.abspath(os.fspath(path)))


def _label(path: Path) -> str:
    """``../folder/name``: the last two components of the path.

    The menu keeps only what tells two same-named files apart - the folder
    they sit in. The full path stays in the tooltip.
    """
    parent = path.parent
    if not parent.name:
        return path.name
    return f"../{parent.name}/{path.name}"


class RecentHistory:
    """The last opened files, most recent first, capped at the limit."""

    def __init__(
        self,
        settings: Settings,
        parent: QWidget,
        open_file: Callable[[Path], object],
    ) -> None:
        self._settings = settings
        self._open_file = open_file
        self.menu = QMenu("Open &Recent", parent)
        # The second line only carries the tail of the path; the tooltip
        # shows the whole one.
        self.menu.setToolTipsVisible(True)
        self.refresh()

    @property
    def limit(self) -> int:
        """How many entries are kept; at least one, 4 unless configured."""
        return max(1, self._settings.get_int(LIMIT_KEY, DEFAULT_LIMIT))

    def paths(self) -> list[Path]:
        """The stored entries, most recent first, capped at the limit.

        Capping here keeps a hand-edited ``history/limit`` authoritative: the
        menu never shows more entries than the setting allows.
        """
        stored = self._settings.get_string_list(FILES_KEY)
        return [Path(item) for item in stored[: self.limit]]

    def remember(self, path: Path) -> None:
        """Move ``path`` to the front of the list and drop the overflow."""
        key = _absolute(path)
        entries = [key] + [p for p in self.paths() if _absolute(p) != key]
        self._store(entries[: self.limit])

    def forget(self, path: Path) -> None:
        """Drop ``path``, for entries whose file is gone or no longer opens."""
        key = _absolute(path)
        entries = [p for p in self.paths() if _absolute(p) != key]
        self._store(entries)

    def refresh(self) -> None:
        """Rebuild the submenu from the stored list.

        ``clear()`` deletes the actions the menu owns, so both the entries
        and the placeholder are created fresh on every pass.
        """
        self.menu.clear()
        paths = self.paths()
        if not paths:
            placeholder = QAction("No recent files", self.menu)
            placeholder.setEnabled(False)
            self.menu.addAction(placeholder)
            return
        for path in paths:
            action = QAction(_label(path), self.menu)
            action.setToolTip(str(path))
            action.triggered.connect(
                lambda checked=False, target=path: self._open_file(target)
            )
            self.menu.addAction(action)

    def _store(self, entries: list[Path]) -> None:
        """Persist ``entries``; unchanged lists are not written again."""
        current = [str(p) for p in self.paths()]
        if [str(p) for p in entries] == current:
            return
        self._settings.set_string_list(FILES_KEY, [str(p) for p in entries])
        self.refresh()
