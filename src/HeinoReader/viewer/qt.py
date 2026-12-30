"""QTextEdit-based markdown viewer (the default backend).

Qt's rich text engine supports only a small HTML/CSS subset: borders and
padding apply to table cells only, and block backgrounds repeat per line.
This backend is therefore a faster, lighter default; the WebEngine backend
in ``web.py`` can be switched on for faithful rendering.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from pathlib import Path
from urllib.parse import unquote

from PySide6.QtCore import QPoint, Qt, QUrl
from PySide6.QtGui import (
    QFont,
    QFontInfo,
    QFontMetricsF,
    QImage,
    QPixmap,
    QTextCursor,
    QTextDocument,
    QTextImageFormat,
    QTextLength,
    QTextTable,
)
from PySide6.QtWidgets import QTextEdit, QWidget

from ..layout import content_layout, vertical_margins
from ..utils import open_external
from .images import RemoteImageLoader, is_remote, placeholder_image
from .render import (
    _resolve_relative_paths,
    cell_border_width,
    markdown_to_html,
    qt_stylesheet,
    viewer_body_point_size,
    viewer_font_families,
)


def viewer_font(scale: float = 1.0) -> QFont:
    """The document font for the viewer at the given zoom level.

    A point size, not a pixel size: Qt scales points with the screen DPI, so
    the view follows the desktop like every other Qt widget. Heading and
    inline sizes are left to Qt's own HTML scale, which is relative to this
    font and therefore scales with it.
    """
    font = QFont()
    families = viewer_font_families()
    if families:
        font.setFamilies(families)
    font.setPointSizeF(viewer_body_point_size() * scale)
    return font


class QtMarkdownView(QTextEdit):
    """Markdown viewer rendered by Qt's rich-text engine."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setReadOnly(True)
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)
        # The column width is derived from the viewport width. A vertical
        # scrollbar that appears later would narrow the viewport without a
        # resize event, leaving the document laid out for the wider viewport —
        # which Qt answers with a horizontal scrollbar. Keeping the bar always
        # shown keeps the viewport width constant.
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self._base_dir: Path | None = None
        self._link_handler: Callable[[QUrl], None] | None = None
        self._anchors: dict[str, int] = {}
        self._pending_anchor: str | None = None
        self._press_pos: QPoint | None = None
        self._last_open: tuple[str, float] | None = None
        self._has_images = False
        self._fit_width = -1
        self._scale = 1.0
        self._wrap_code = True
        self._remote_enabled = True
        self._remote = RemoteImageLoader(self)
        self._remote.loaded.connect(self._on_remote_loaded)
        self._remote.failed.connect(self._on_remote_failed)
        # document.css styles colors, spacing and structure. Its typography
        # cannot come from a body rule here: setDefaultStyleSheet() never
        # matches one, because setHtml() parses a fragment without <body>.
        # The base font is therefore the document font, the line heights are
        # re-referenced to Qt's own metrics by qt_stylesheet(), and the
        # relative heading sizes are Qt's own HTML scale.
        font = viewer_font(self._scale)
        self.setFont(font)
        self.document().setDefaultFont(font)
        self._apply_stylesheet()

    # --------------------------------------------------------------- API

    @property
    def base_dir(self) -> Path | None:
        return self._base_dir

    @property
    def remote_images_enabled(self) -> bool:
        return self._remote_enabled

    def set_base_dir(self, base_dir: Path | None) -> None:
        self._base_dir = base_dir

    def set_link_handler(
        self, handler: Callable[[QUrl], None] | None
    ) -> None:
        """Receive clicked links instead of handing them to the system."""
        self._link_handler = handler

    def set_markdown(self, text: str, *, anchor: str = "") -> None:
        """Render markdown, scrolling to ``anchor`` if given."""
        if self._base_dir is not None:
            text = _resolve_relative_paths(text, self._base_dir)
        html = markdown_to_html(text, qt=True)
        self._has_images = "<img" in html
        self._fit_width = -1  # force a refit for the new content
        scroll = self.verticalScrollBar().value()
        self.setHtml(html)
        self._apply_content_width()
        self._apply_image_resources()
        self._fit_tables()
        self._fit_images()
        self._anchors = self._collect_anchors()
        self._pending_anchor = anchor or None
        # setHtml() replaces the document and with it the scroll position,
        # which would throw a scrolled view back to the top on every
        # re-render - including the one after each pause while typing.
        self.verticalScrollBar().setValue(scroll)
        self._apply_pending_anchor()

    def _collect_anchors(self) -> dict[str, int]:
        """Map ``<a name=...>`` anchor names to their character positions."""
        anchors: dict[str, int] = {}
        block = self.document().begin()
        while block.isValid():
            iterator = block.begin()
            while not iterator.atEnd():
                fragment = iterator.fragment()
                if fragment.isValid() and fragment.charFormat().isAnchor():
                    for name in fragment.charFormat().anchorNames():
                        anchors.setdefault(name, fragment.position())
                iterator += 1
            block = block.next()
        return anchors

    def scroll_to_anchor(self, anchor: str) -> bool:
        """Scroll so the named anchor sits at the top of the view."""
        position = self._anchors.get(anchor)
        if position is None:
            return False
        block = self.document().findBlock(position)
        if not block.isValid():
            return False
        top = self.document().documentLayout().blockBoundingRect(block).top()
        self.verticalScrollBar().setValue(max(0, round(top)))
        return True

    def _apply_pending_anchor(self) -> None:
        """Apply ``_pending_anchor`` once visible; before show() scrollbar max is 0."""
        if self._pending_anchor is None or not self.isVisible():
            return
        anchor = self._pending_anchor
        self._pending_anchor = None
        self.scroll_to_anchor(anchor)

    def _apply_stylesheet(self) -> None:
        """Hand Qt the stylesheet with line heights it can apply directly.

        The correction depends on the document font, so it runs again whenever
        that font changes (zoom).
        """
        font = self.document().defaultFont()
        natural = QFontMetricsF(font).height()
        pixel = QFontInfo(font).pixelSize()
        factor = pixel / natural if natural > 0 and pixel > 0 else 1.0
        self.document().setDefaultStyleSheet(
            qt_stylesheet(pixel_per_natural=factor, wrap_code=self._wrap_code)
        )

    def set_code_wrap(self, enabled: bool) -> None:
        """Wrap wide code lines instead of widening the document.

        The stylesheet only affects the next ``setHtml()``, so the caller
        re-renders the document (``ViewerWindow._render_now``) afterwards.
        Setting the value it already has costs nothing.
        """
        if enabled == self._wrap_code:
            return
        self._wrap_code = enabled
        self._apply_stylesheet()

    def set_remote_images_enabled(self, enabled: bool) -> None:
        self._remote_enabled = enabled

    def set_zoom(self, scale: float) -> None:
        if scale == self._scale:
            return
        self._scale = scale
        font = viewer_font(scale)
        self.setFont(font)
        self.document().setDefaultFont(font)
        self._apply_stylesheet()
        self._refit()

    # ------------------------------------------------------------ layout

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._apply_pending_anchor()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._apply_content_width()
        self._fit_tables()
        self._fit_images()
        self._apply_pending_anchor()

    def _apply_content_width(self) -> int:
        """Centre the text column and keep room above and below it.

        Runs on every resize, so the top and bottom margin follow the window
        height instead of being fixed to the side margin.
        """
        content, margin = content_layout(self.viewport().width())
        if content <= 0:
            return 0
        top, bottom = vertical_margins(self.viewport().height())
        frame = self.document().rootFrame()
        fmt = frame.frameFormat()
        if (
            round(fmt.leftMargin()) != margin
            or round(fmt.rightMargin()) != margin
            or round(fmt.topMargin()) != top
            or round(fmt.bottomMargin()) != bottom
        ):
            fmt.setLeftMargin(margin)
            fmt.setRightMargin(margin)
            fmt.setTopMargin(top)
            fmt.setBottomMargin(bottom)
            frame.setFrameFormat(fmt)
        return content

    # ------------------------------------------------------ remote images

    def _apply_image_resources(self) -> None:
        """Attach cached, placeholder or in-flight resources for images.

        Remote images go through the loader; a local one whose file is gone
        gets the same placeholder, because Qt then has no resource at all and
        would show nothing.
        """
        if not self._has_images:
            return
        for _, _, image in self._image_fragments():
            if is_remote(image.name()):
                self._apply_remote_resource(image.name())
            else:
                self._apply_local_resource(image.name())

    def _apply_local_resource(self, name: str) -> None:
        """Placeholder for a local image file that does not exist."""
        url = QUrl(name)
        if url.scheme() not in ("", "file"):
            return  # data: and friends are not files on disk
        path = Path(url.toLocalFile() or name)
        if path.exists():
            return
        self.document().addResource(
            QTextDocument.ResourceType.ImageResource, url, placeholder_image(name)
        )

    def _apply_remote_resource(self, url: str) -> None:
        document = self.document()
        image = self._remote.cached(url)
        if image is not None:
            document.addResource(
                QTextDocument.ResourceType.ImageResource, QUrl(url), image
            )
            return
        document.addResource(
            QTextDocument.ResourceType.ImageResource,
            QUrl(url),
            placeholder_image(url),
        )
        # A URL that already failed stays on its placeholder instead of being
        # downloaded again on every re-render.
        if self._remote_enabled and not self._remote.is_failed(url):
            self._remote.fetch(url)

    def _on_remote_loaded(self, url: str, image: QImage) -> None:
        self.document().addResource(
            QTextDocument.ResourceType.ImageResource, QUrl(url), image
        )
        self._refit()

    def _on_remote_failed(self, url: str) -> None:
        self.document().addResource(
            QTextDocument.ResourceType.ImageResource,
            QUrl(url),
            placeholder_image(url),
        )
        self._refit()

    # ------------------------------------------------------------- images

    def _image_fragments(self) -> list[tuple[int, int, QTextImageFormat]]:
        """Every image fragment as (position, length, format).

        A snapshot: both callers change the document while they walk it.
        """
        found = []
        block = self.document().begin()
        while block.isValid():
            iterator = block.begin()
            while not iterator.atEnd():
                fragment = iterator.fragment()
                if fragment.isValid() and fragment.charFormat().isImageFormat():
                    found.append(
                        (
                            fragment.position(),
                            fragment.length(),
                            fragment.charFormat().toImageFormat(),
                        )
                    )
                iterator += 1
            block = block.next()
        return found

    def _refit(self) -> None:
        self._fit_width = -1
        self._fit_tables()
        self._fit_images()

    def _column_tables(self):
        """Tables that take their width from their content.

        Code blocks and quotes are tables too, but they are declared as a
        percentage of the column and already fit.
        """
        for frame in self.document().rootFrame().childFrames():
            if isinstance(frame, QTextTable):
                width = frame.format().width()
                if width.type() != QTextLength.Type.PercentageLength:
                    yield frame

    def _fit_tables(self) -> None:
        """Give markdown tables the exact width of the text column.

        Qt lays a table out at the width of its cell area and draws the outer
        cell borders outside it, so a table that fills the column ends up a
        few pixels wider than the viewport, which Qt answers with a horizontal
        scrollbar under the text. Reserving the border width keeps it inside.
        Tables that cannot shrink below their minimum stay wider.
        """
        content, _ = content_layout(self.viewport().width())
        if content <= 0:
            return
        width = max(0.0, content - 2 * cell_border_width())
        for table in self._column_tables():
            fmt = table.format()
            current = fmt.width()
            if (
                current.type() == QTextLength.Type.FixedLength
                and round(current.rawValue()) == round(width)
            ):
                continue
            fmt.setWidth(QTextLength(QTextLength.Type.FixedLength, width))
            table.setFormat(fmt)

    def _fit_images(self) -> None:
        """Scale oversized images down to the text column width."""
        if not self._has_images:
            return
        content, _ = content_layout(self.viewport().width())
        if content <= 0 or content == self._fit_width:
            return
        self._fit_width = content
        document = self.document()

        scroll = self.verticalScrollBar().value()
        changed = False
        for position, length, image in self._image_fragments():
            if self._fit_image(document, image, content):
                cursor = QTextCursor(document)
                cursor.setPosition(position)
                cursor.setPosition(
                    position + length, QTextCursor.MoveMode.KeepAnchor
                )
                cursor.setCharFormat(image)
                changed = True
        if changed:
            self.verticalScrollBar().setValue(scroll)

    @staticmethod
    def _fit_image(
        document: QTextDocument, image: QTextImageFormat, available: int
    ) -> bool:
        """Give an oversized image a width that fits; return True if changed."""
        resource = document.resource(
            QTextDocument.ResourceType.ImageResource, QUrl(image.name())
        )
        if not isinstance(resource, (QPixmap, QImage)) or resource.isNull():
            return False
        width, height = resource.width(), resource.height()
        if width <= 0 or height <= 0:
            return False
        target = min(width, available)
        new_height = round(height * target / width)
        if (
            round(image.width()) == target
            and round(image.height()) == new_height
        ):
            return False
        image.setWidth(target)
        image.setHeight(new_height)
        return True

    # -------------------------------------------------------------- links

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_pos = event.position().toPoint()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        position = event.position().toPoint()
        super().mouseMoveEvent(event)
        href = self._anchor_href(position)
        if href:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            self.setToolTip(href)
        else:
            self.setCursor(Qt.CursorShape.IBeamCursor)
            self.setToolTip("")

    def mouseReleaseEvent(self, event) -> None:
        super().mouseReleaseEvent(event)
        if event.button() != Qt.MouseButton.LeftButton or self._press_pos is None:
            return
        release_pos = event.position().toPoint()
        moved = (release_pos - self._press_pos).manhattanLength()
        self._press_pos = None
        if moved > 4:  # a selection drag, not a click
            return
        href = self._anchor_href(release_pos)
        if href.startswith("#"):
            self.scroll_to_anchor(unquote(href[1:]))
            return
        url = self._link_url(href)
        if url is None:
            return
        now = time.monotonic()
        if (
            self._last_open is not None
            and self._last_open[0] == url.toString()
            and now - self._last_open[1] < 0.4
        ):
            return
        self._last_open = (url.toString(), now)
        (self._link_handler or open_external)(url)

    def _anchor_href(self, position: QPoint) -> str:
        """Return the link target under the given position, or an empty string."""
        cursor = self.cursorForPosition(position)
        href = cursor.charFormat().anchorHref()
        if not href:
            neighbor = QTextCursor(cursor)
            neighbor.movePosition(QTextCursor.MoveOperation.Right)
            href = neighbor.charFormat().anchorHref()
        return href

    def _link_url(self, href: str) -> QUrl | None:
        """Resolve an anchor target to a file or external URL, keeping #hash."""
        if not href or href.startswith("#"):
            return None
        url = QUrl(href)
        if url.scheme():
            return url
        path = url.path()
        if not path:
            return None
        if not path.startswith("/"):
            if self._base_dir is None:
                return None
            path = str(self._base_dir / path)
        resolved = QUrl.fromLocalFile(str(Path(path).resolve()))
        if url.hasFragment():
            resolved.setFragment(url.fragment())
        return resolved
