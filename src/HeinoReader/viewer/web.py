"""QtWebEngine-based markdown viewer (opt-in, full HTML/CSS fidelity).

This module is imported lazily: selecting the web renderer is what loads
Chromium, so a Qt-rendered start never pays for it.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QUrl, Signal
from PySide6.QtGui import QColor
from PySide6.QtWebEngineCore import (
    QWebEnginePage,
    QWebEngineProfile,
    QWebEngineScript,
    QWebEngineSettings,
    QWebEngineUrlRequestInfo,
    QWebEngineUrlRequestInterceptor,
)
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QWidget

from ..utils import open_external
from .render import render_html_document


class MarkdownPage(QWebEnginePage):
    """Web page that hands link clicks to a handler outside Chromium.

    Loading or opening dialogs inside acceptNavigationRequest() is reentrant
    on Chromium's navigation controller (SIGTRAP), so link_clicked is queued.
    """

    link_clicked = Signal(QUrl)

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.link_handler: Callable[[QUrl], None] | None = None
        self.link_clicked.connect(
            self._dispatch_link, Qt.ConnectionType.QueuedConnection
        )

    def set_link_handler(self, handler: Callable[[QUrl], None] | None) -> None:
        self.link_handler = handler

    def _dispatch_link(self, url: QUrl) -> None:
        (self.link_handler or open_external)(url)

    def acceptNavigationRequest(
        self, url, nav_type, is_main_frame
    ):
        if nav_type == QWebEnginePage.NavigationType.NavigationTypeLinkClicked:
            self.link_clicked.emit(url)
            return False
        return super().acceptNavigationRequest(url, nav_type, is_main_frame)


class RemoteImageFilter(QWebEngineUrlRequestInterceptor):
    """Blocks http(s) image requests when remote images are disabled."""

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.enabled = True

    def interceptRequest(self, info) -> None:
        if self.enabled:
            return
        if (
            info.resourceType()
            == QWebEngineUrlRequestInfo.ResourceType.ResourceTypeImage
            and info.requestUrl().scheme() in ("http", "https")
        ):
            info.block(True)


class WebMarkdownView(QWebEngineView):
    """Render the markdown document as HTML in a real HTML engine.

    QTextDocument only supports a small CSS subset (borders and padding
    work on table cells only, and block backgrounds repeat per line), so a
    Chromium view is used for a faithful rendering. The look lives in
    ``document.css``.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._base_dir: Path | None = None
        self._wrap_code = True
        self._pending_anchor: str | None = None
        self._profile = QWebEngineProfile(self)
        self._image_filter = RemoteImageFilter(self._profile)
        self._profile.setUrlRequestInterceptor(self._image_filter)
        self._page = MarkdownPage(self._profile, self)
        self._page.setBackgroundColor(QColor("#ffffff"))
        self.setPage(self._page)
        # Qt destroys a profile only after its pages are gone. Both were
        # children of the view, so the profile could go first, which Qt
        # answers with "Release of profile requested but WebEnginePage still
        # not deleted" and a crash at shutdown. Handing the profile to the
        # page fixes the order: the view deletes the page, the page deletes
        # the profile.
        self._profile.setParent(self._page)

        settings = self._page.settings()
        settings.setAttribute(
            QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, True
        )
        settings.setAttribute(
            QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, True
        )
        settings.setAttribute(
            QWebEngineSettings.WebAttribute.JavascriptEnabled, False
        )
        self.loadFinished.connect(self._apply_pending_anchor)

    @property
    def base_dir(self) -> Path | None:
        return self._base_dir

    @property
    def remote_images_enabled(self) -> bool:
        return self._image_filter.enabled

    def set_base_dir(self, base_dir: Path | None) -> None:
        """Set the directory used to resolve relative links and images."""
        self._base_dir = base_dir

    def set_link_handler(
        self, handler: Callable[[QUrl], None] | None
    ) -> None:
        """Receive clicked links instead of handing them to the system."""
        self._page.set_link_handler(handler)

    def set_markdown(self, text: str, *, anchor: str = "") -> None:
        """Render markdown as HTML, scrolling to ``anchor`` once loaded."""
        self._pending_anchor = anchor or None
        base = (
            QUrl.fromLocalFile(str(self._base_dir) + "/")
            if self._base_dir is not None
            else QUrl("about:blank")
        )
        self.setHtml(render_html_document(text, wrap_code=self._wrap_code), base)

    def _apply_pending_anchor(self, ok: bool) -> None:
        # Rejected link navigations also emit loadFinished(False).
        if not ok or self._pending_anchor is None:
            return
        anchor = self._pending_anchor
        self._pending_anchor = None
        self.scroll_to_anchor(anchor)

    def scroll_to_anchor(self, anchor: str) -> bool:
        """Scroll to ``anchor`` via ApplicationWorld (page JS stays off)."""
        name = json.dumps(anchor)
        code = (
            "(() => {"
            f"const el = document.getElementById({name})"
            f" || document.getElementsByName({name})[0];"
            "if (el) { el.scrollIntoView(); }"
            "})()"
        )
        self.page().runJavaScript(
            code, QWebEngineScript.ScriptWorldId.ApplicationWorld
        )
        return True

    def set_code_wrap(self, enabled: bool) -> None:
        """Wrap wide code lines; the caller re-renders the document."""
        self._wrap_code = enabled

    def set_remote_images_enabled(self, enabled: bool) -> None:
        self._image_filter.enabled = enabled

    def set_zoom(self, scale: float) -> None:
        self.setZoomFactor(scale)
