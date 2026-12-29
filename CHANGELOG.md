# Changelog

## [Unreleased]

### Added

- Links to local Markdown files open in Heino Reader instead of an external
  application — in their own window, at the top or at `#anchor` — so the
  current window keeps its position and unsaved edits. In-page `#anchor`
  links scroll to the heading in place.
- External and local non-markdown links ask for confirmation before opening
  in the system default application.

### Fixed

- Switching the Web Engine renderer on and off and then closing the window no
  longer leaves a parked Chromium view behind that crashes on exit.

## [0.4.0] - 2026-12-28

### Added

- `File → Open Recent` lists the last four opened files, newest first; an
  entry reads `../folder/name`, the count is `history/limit` in
  `settings.ini`.

### Changed

- PySide6 6.12.1 on every supported interpreter; the pin of Python 3.10/3.11
  to 6.11 is gone (PYSIDE-3474 fixed).

### Fixed

- Saving keeps the line endings of the file and any bytes that are not valid
  UTF-8, instead of rewriting the whole file to LF and to `?` characters.
- `File → Open` shows why a file was refused instead of doing nothing.
- A file replaced by another program (delete-then-write) is watched again and
  reloaded, and it keeps its entry in `Open Recent`.
- A relative path on the command line is made absolute, so relative images and
  links resolve against the document's folder.
- A failed save is reported in a dialog instead of only on stderr.
- A config directory that cannot be created no longer stops the app from
  starting; the session then runs on the defaults.
- The window keeps its title and the `[*]` modified marker when the file given
  on the command line is refused.
- The Qt viewer keeps its scroll position when the document is re-rendered.
- A document ending in a blockquoted table no longer blanks the view
  (markdown-it-py 4.4.0).
- Source-editor headings scale with the zoom instead of staying at a fixed size.
- Tab / Shift+Tab keeps all selected lines selected after indenting.
- A remote image that failed to load is not downloaded again on every re-render.
- A missing local image shows the same placeholder as an unavailable remote one.
- Switching renderers keeps the document's folder for relative links and images.
- HTML `<img src>` without quotes is resolved against the document's folder.
- Both renderers show the same text column width.

## [0.3.0] - 2026-11-06

### Added

- Viewer: `View → Wrap Code` (default on) keeps long code lines inside the
  text column.
- Viewer: the zoom level is remembered across restarts.

### Changed

- Viewer: the vertical scrollbar is always visible, so the column keeps its
  width when the bar appears.
- PySide6 6.12 on Python 3.12 and newer; 3.10/3.11 stay on 6.11.3 until 6.12.1
  is released (PYSIDE-3474).

### Fixed

- Viewer: tables that fill the column no longer stick out by their cell borders
  and add a horizontal scrollbar.
- Web Engine renderer: closing the window no longer warns about a released
  profile or crashes on shutdown.
- Viewer: the zoom applies to both renderers, so switching back no longer
  restores an older value.
- Editor: line numbers come back on startup when they were enabled.
- Editor: `**bold**` is bold instead of italic.

## [0.2.2] - 2026-10-27

### Added

- Source editor: Enter continues quote and list markers, empty items end them.
- Toolbar lists, quote and heading start on an empty line.
- Editor: Undo, Redo, toolbar buttons.

### Changed

- Viewer: debounced rendering, CSS line heights, lazy highlighting.
- Editor: text size follows the viewer and the zoom.

### Fixed

- Qt viewer on HiDPI: font size and line spacing now follow `document.css`.
- Editor: unsaved changes, close prompt, title marker.

## [0.2.1] - 2026-10-27

### Changed

- Renamed to heino-reader: package `HeinoReader`, command `heino-reader`,
  config `~/.config/heino-reader`.
- Install size 675 MB → 258 MB via `PySide6-Essentials`.
- QtWebEngine moved to the optional `web` extra.

### Added

- UI hint for the optional Web Engine renderer.
- MIT license.

### Fixed

- Startup without `pyside6-addons` falls back to the Qt renderer.
