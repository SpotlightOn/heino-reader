"""The open document: its file, its text and the unsaved-changes state.

Holds no Qt widget, so the save and discard rules can be exercised without a
window. The window keeps the widgets in sync with these plain values.
"""

from __future__ import annotations

import sys
from pathlib import Path


def _line_ending(text: str) -> str:
    """The line ending ``text`` uses, judged by its first line break."""
    for ending in ("\r\n", "\n", "\r"):
        if ending in text:
            return ending
    return "\n"


def _on_lf(text: str) -> str:
    """Put the text on LF, the line ending the editor and the renderers use."""
    return text.replace("\r\n", "\n").replace("\r", "\n")


class Document:
    """Markdown text, the file it belongs to and whether they still match."""

    def __init__(self, markdown: str = "") -> None:
        self.path: Path | None = None
        self.markdown = markdown
        self.saved_text = markdown
        # Line ending of the file this text came from; a save writes it back
        # that way instead of silently converting the whole file to LF.
        self.line_ending = "\n"
        # Why the last write failed, for the dialog the window shows.
        self.write_error = ""

    @property
    def name(self) -> str:
        """File name for prompts, or a stand-in before the first save."""
        return self.path.name if self.path is not None else "This document"

    @property
    def is_modified(self) -> bool:
        """True while the text differs from what the file holds.

        Comparing texts instead of latching a flag means undoing back to the
        saved state counts as clean again.
        """
        return self.markdown != self.saved_text

    def read(self, path: Path) -> bool:
        """Load ``path`` and make it the current file; False on a read error.

        Two things are preserved for the next save: bytes that are not valid
        UTF-8 (kept as surrogates) and the line endings (kept in
        ``line_ending``, while the text itself is put on LF, which is what
        the editor and the renderers work with).
        """
        try:
            with path.open(
                "r", encoding="utf-8", errors="surrogateescape", newline=""
            ) as handle:
                raw = handle.read()
        except OSError as error:
            print(f"heino-reader: cannot read {path}: {error}", file=sys.stderr)
            return False
        self.line_ending = _line_ending(raw)
        text = _on_lf(raw)
        self.markdown = text
        self.saved_text = text
        self.path = path
        return True

    def write(self, path: Path) -> bool:
        """Write the current text to ``path``; False on an OS error.

        The file keeps its own shape: the line endings recorded on read are
        applied again and unconvertible bytes are written back untouched.
        """
        try:
            text = _on_lf(self.markdown)
            if self.line_ending == "\r\n":
                text = text.replace("\n", "\r\n")
            with path.open(
                "w", encoding="utf-8", errors="surrogateescape", newline=""
            ) as handle:
                handle.write(text)
        except OSError as error:
            self.write_error = str(error)
            print(f"heino-reader: cannot save {path}: {error}", file=sys.stderr)
            return False
        self.write_error = ""
        self.saved_text = self.markdown
        return True

    def adopt(self, path: Path) -> None:
        """Make ``path`` the file this text belongs to."""
        self.path = path
