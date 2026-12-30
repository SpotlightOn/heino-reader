"""Link classification and opening links in new windows or at anchors."""

from __future__ import annotations

import pytest
from PySide6.QtCore import Qt, QUrl
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

import HeinoReader.window as window_module
from HeinoReader.links import (
    LINK_ANCHOR,
    LINK_EXTERNAL,
    LINK_MARKDOWN,
    LINK_MISSING,
    classify_link,
)
from HeinoReader.viewer import web_engine_available
from HeinoReader.window import ViewerWindow


@pytest.fixture
def confirm_external(monkeypatch):
    """Record external-link prompts and decide their answer."""
    calls = []
    answer = [True]

    def ask(parent, target):
        calls.append(target)
        return answer[0]

    monkeypatch.setattr(window_module, "ask_external_link", ask)
    monkeypatch.setattr(
        window_module, "open_external", lambda url: calls.append(url)
    )
    return calls, answer


def make_window(qtbot, path, renderer=None) -> ViewerWindow:
    window = ViewerWindow(path, renderer=renderer)
    qtbot.addWidget(window)
    window.show()
    QApplication.processEvents()
    return window


def top_windows() -> list[ViewerWindow]:
    return [
        w
        for w in QApplication.topLevelWidgets()
        if isinstance(w, ViewerWindow)
    ]


def click_link(window, text: str = "target") -> None:
    view = window.viewer
    cursor = view.textCursor()
    cursor.setPosition(view.toPlainText().index(text))
    point = view.cursorRect(cursor).center()
    QTest.mouseClick(
        view.viewport(),
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        point,
    )
    QApplication.processEvents()


# ----------------------------------------------------------- classification


def test_local_markdown_url_is_internal(tmp_path):
    doc = tmp_path / "other.md"
    doc.write_text("# Other\n", encoding="utf-8")

    target = classify_link(QUrl.fromLocalFile(str(doc)))

    assert target.kind == LINK_MARKDOWN
    assert target.path == doc


def test_missing_markdown_url_is_reported(tmp_path):
    missing = tmp_path / "missing.md"

    target = classify_link(QUrl.fromLocalFile(str(missing)))

    assert target.kind == LINK_MISSING
    assert target.path == missing
    assert target.reason == "the file does not exist"


@pytest.mark.parametrize(
    "url",
    [
        "https://example.org/page",
        "http://example.org",
        "mailto:heino@example.org",
        "//example.org/page",
    ],
)
def test_scheme_and_protocol_relative_links_are_external(url):
    assert classify_link(QUrl(url)).kind == LINK_EXTERNAL


@pytest.mark.parametrize(
    "url",
    [
        "#chapter",
        "file:///tmp/docs/#chapter",
        "about:blank#chapter",
    ],
)
def test_anchor_links_carry_their_fragment(url):
    target = classify_link(QUrl(url))

    assert target.kind == LINK_ANCHOR
    assert target.fragment == "chapter"


def test_local_non_markdown_file_is_external(tmp_path):
    pdf = tmp_path / "manual.pdf"
    pdf.write_bytes(b"%PDF-1.4\n")

    assert classify_link(QUrl.fromLocalFile(str(pdf))).kind == LINK_EXTERNAL


def test_relative_markdown_target_resolves_against_base_dir(tmp_path):
    (tmp_path / "notes").mkdir()
    doc = tmp_path / "notes" / "a b.md"
    doc.write_text("# A\n", encoding="utf-8")

    target = classify_link(QUrl("a%20b.md"), tmp_path / "notes")

    assert target.kind == LINK_MARKDOWN
    assert target.path == doc


def test_markdown_fragment_is_kept_on_the_target(tmp_path):
    doc = tmp_path / "api.md"
    doc.write_text("# API\n\n## Internal\n", encoding="utf-8")
    file_url = QUrl.fromLocalFile(str(doc))
    file_url.setFragment("internal")

    relative = classify_link(QUrl("api.md#internal"), tmp_path)
    file_target = classify_link(file_url, tmp_path)

    assert relative.kind == LINK_MARKDOWN
    assert relative.path == doc
    assert relative.fragment == "internal"
    assert file_target.kind == LINK_MARKDOWN
    assert file_target.path == doc
    assert file_target.fragment == "internal"


def test_relative_target_without_base_dir_is_external(tmp_path):
    assert classify_link(QUrl("other.md")).kind == LINK_EXTERNAL


def test_empty_url_is_an_anchor_without_fragment():
    target = classify_link(QUrl(""))

    assert target.kind == LINK_ANCHOR
    assert target.fragment == ""


def test_query_only_url_without_path_is_an_anchor():
    target = classify_link(QUrl("?page=2"))

    assert target.kind == LINK_ANCHOR
    assert target.fragment == ""


def test_absolute_path_without_file_scheme_needs_no_base_dir(tmp_path):
    doc = tmp_path / "other.md"
    doc.write_text("# Other\n", encoding="utf-8")

    target = classify_link(QUrl(str(doc)))

    assert target.kind == LINK_MARKDOWN
    assert target.path == doc


# --------------------------------------------------------- new windows


def test_clicking_an_internal_markdown_link_opens_a_new_window(
    qtbot, tmp_path
):
    target = tmp_path / "other.md"
    body = "\n\n".join(f"Paragraph {i}." for i in range(200))
    target.write_text(f"# Other Document\n\n{body}\n", encoding="utf-8")
    start = tmp_path / "start.md"
    start.write_text(f"read [target](other.md)\n\n{body}\n", encoding="utf-8")
    window = make_window(qtbot, start)
    bar = window.viewer.verticalScrollBar()
    bar.setValue(min(40, bar.maximum()))
    parent_scroll = bar.value()
    before = set(top_windows())

    click_link(window)

    added = [w for w in top_windows() if w not in before]
    assert len(added) == 1
    child = added[0]
    qtbot.addWidget(child)
    assert child.document.path == target
    assert "Other Document" in child.document.markdown
    assert child.isVisible()
    # The original window stays open with its own document and scroll offset.
    assert window.isVisible()
    assert window.document.path == start
    assert bar.value() == parent_scroll


def test_a_plain_link_opens_the_new_window_at_the_top(qtbot, tmp_path):
    target = tmp_path / "other.md"
    body = "\n\n".join(f"Paragraph {i}." for i in range(200))
    target.write_text(f"# Other\n\n{body}\n", encoding="utf-8")
    start = tmp_path / "start.md"
    start.write_text("read [target](other.md)\n", encoding="utf-8")
    window = make_window(qtbot, start)

    child = window.open_in_new_window(target, anchor="")
    qtbot.addWidget(child)
    QApplication.processEvents()

    assert child.viewer.verticalScrollBar().value() == 0


def test_a_markdown_hash_link_opens_a_new_window_at_the_anchor(
    qtbot, tmp_path
):
    api = tmp_path / "api.md"
    body = "\n\n".join(f"Paragraph {i} " + "text " * 30 for i in range(80))
    api.write_text(
        f"# API\n\n{body}\n\n## Internal Stuff\n\nTarget section.\n\n{body}\n",
        encoding="utf-8",
    )
    start = tmp_path / "start.md"
    start.write_text("see [target](api.md#internal-stuff)\n", encoding="utf-8")
    window = make_window(qtbot, start)
    before = set(top_windows())

    click_link(window)

    added = [w for w in top_windows() if w not in before]
    assert len(added) == 1
    child = added[0]
    qtbot.addWidget(child)
    assert child.document.path == api
    bar = child.viewer.verticalScrollBar()
    assert 0 < bar.value() < bar.maximum()
    assert window.document.path == start


def test_an_in_page_hash_link_scrolls_without_opening_a_window(
    qtbot, tmp_path, confirm_external
):
    calls, _ = confirm_external
    body = "\n\n".join(f"Paragraph {i} " + "text " * 30 for i in range(80))
    start = tmp_path / "start.md"
    start.write_text(
        f"jump to [target](#second-part)\n\n{body}\n\n"
        f"## Second Part\n\nEnd.\n",
        encoding="utf-8",
    )
    window = make_window(qtbot, start)
    before = set(top_windows())

    click_link(window)

    assert set(top_windows()) == before
    assert window.viewer.verticalScrollBar().value() > 0
    assert calls == []
    assert window.document.path == start


def test_handle_link_with_fragment_scrolls_via_viewer_area(
    qtbot, tmp_path, confirm_external
):
    calls, _ = confirm_external
    body = "\n\n".join(f"Paragraph {i} " + "text " * 30 for i in range(80))
    start = tmp_path / "start.md"
    start.write_text(
        f"# Start\n\n{body}\n\n## Second Part\n\nEnd.\n",
        encoding="utf-8",
    )
    window = make_window(qtbot, start)
    before = set(top_windows())

    window._handle_link(QUrl("#second-part"))

    assert window.viewer.verticalScrollBar().value() > 0
    assert window.viewer_area.scroll_to_anchor("second-part") is True
    assert set(top_windows()) == before
    assert calls == []


def test_handle_link_with_empty_fragment_does_not_scroll(
    qtbot, tmp_path, confirm_external
):
    calls, _ = confirm_external
    start = tmp_path / "start.md"
    start.write_text("# Start\n\nBody.\n", encoding="utf-8")
    window = make_window(qtbot, start)
    before = set(top_windows())

    window._handle_link(QUrl(""))

    assert window.viewer.verticalScrollBar().value() == 0
    assert set(top_windows()) == before
    assert calls == []


def test_link_click_does_not_prompt_about_parent_unsaved_changes(
    qtbot, tmp_path, monkeypatch
):
    target = tmp_path / "other.md"
    target.write_text("# Other\n", encoding="utf-8")
    start = tmp_path / "start.md"
    start.write_text("read [target](other.md)\n", encoding="utf-8")
    window = make_window(qtbot, start)
    window.actions.edit_mode.trigger()
    window.editor.source.setPlainText("edited [target](other.md)\n")
    prompts = []
    monkeypatch.setattr(
        window_module,
        "ask_discard_changes",
        lambda parent, name: prompts.append(name) or "discard",
    )
    before = set(top_windows())

    click_link(window)

    assert prompts == []
    assert window.document.is_modified
    assert window.document.path == start
    added = [w for w in top_windows() if w not in before]
    assert len(added) == 1
    qtbot.addWidget(added[0])
    assert added[0].document.path == target


def test_child_window_inherits_renderer_and_zoom(qtbot, tmp_path):
    doc = tmp_path / "doc.md"
    doc.write_text("# Doc\n", encoding="utf-8")
    other = tmp_path / "other.md"
    other.write_text("# Other\n", encoding="utf-8")
    window = make_window(qtbot, doc)
    window.set_scale(1.4)

    child = window.open_in_new_window(other)
    qtbot.addWidget(child)

    assert child.scale == 1.4
    assert child.viewer_area.kind == window.viewer_area.kind


def test_clicking_a_missing_markdown_link_shows_a_warning(
    qtbot, tmp_path, monkeypatch
):
    start = tmp_path / "start.md"
    start.write_text("read [target](missing.md)\n", encoding="utf-8")
    window = make_window(qtbot, start)
    warnings = []
    monkeypatch.setattr(
        QMessageBox, "warning", lambda parent, title, text: warnings.append(text)
    )
    before = set(top_windows())

    click_link(window)

    assert warnings == ["Cannot open missing.md: the file does not exist."]
    assert window.document.path == start
    assert set(top_windows()) == before


def test_clicking_an_external_link_confirms_before_opening(
    qtbot, tmp_path, confirm_external
):
    calls, answer = confirm_external
    start = tmp_path / "start.md"
    start.write_text("see [target](https://example.org)\n", encoding="utf-8")
    window = make_window(qtbot, start)

    answer[0] = False
    click_link(window)
    assert calls == ["https://example.org"]
    assert window.document.path == start

    window.viewer._last_open = None
    answer[0] = True
    click_link(window)
    assert calls == [
        "https://example.org",
        "https://example.org",
        QUrl("https://example.org"),
    ]


# ------------------------------------------------------ window lifetime


def test_quit_and_close_actions_close_only_their_own_window(qtbot, tmp_path):
    a = tmp_path / "a.md"
    b = tmp_path / "b.md"
    a.write_text("# A\n", encoding="utf-8")
    b.write_text("# B\n", encoding="utf-8")
    first = make_window(qtbot, a)
    second = make_window(qtbot, b)
    child = first.open_in_new_window(b)
    qtbot.addWidget(child)

    child.actions.quit.trigger()
    assert not child.isVisible()
    assert first.isVisible()
    assert second.isVisible()

    second.actions.close.trigger()
    assert not second.isVisible()
    assert first.isVisible()


def test_closing_one_window_never_prompts_for_unsaved_edits_in_another(
    qtbot, tmp_path, monkeypatch
):
    a = tmp_path / "a.md"
    b = tmp_path / "b.md"
    a.write_text("# A\n", encoding="utf-8")
    b.write_text("# B\n", encoding="utf-8")
    edited = make_window(qtbot, a)
    edited.actions.edit_mode.trigger()
    edited.editor.source.setPlainText("# Unsaved edit\n")
    child = edited.open_in_new_window(b)
    qtbot.addWidget(child)

    prompts = []
    monkeypatch.setattr(
        window_module,
        "ask_discard_changes",
        lambda parent, name: prompts.append(name) or "cancel",
    )

    child.actions.quit.trigger()

    assert prompts == []
    assert not child.isVisible()
    assert edited.isVisible()
    assert edited.document.is_modified


# ---------------------------------------------------------- web backend


def test_web_backend_uses_the_same_queued_link_handler(
    qtbot, tmp_path, confirm_external
):
    if not web_engine_available():
        pytest.skip("QtWebEngine is not installed")
    from PySide6.QtWebEngineCore import QWebEnginePage

    calls, answer = confirm_external
    other = tmp_path / "other.md"
    other.write_text("# Other\n", encoding="utf-8")
    start = tmp_path / "start.md"
    start.write_text("see [target](https://example.org)\n", encoding="utf-8")
    window = ViewerWindow(start, renderer="web")
    qtbot.addWidget(window)
    window.show()
    QApplication.processEvents()
    before = set(top_windows())

    answer[0] = False
    page = window.viewer_area.view._page
    assert page.acceptNavigationRequest(
        QUrl("https://example.org"),
        QWebEnginePage.NavigationType.NavigationTypeLinkClicked,
        True,
    ) is False
    # The handler is queued, so it has not run synchronously in the callback.
    assert calls == []
    QApplication.processEvents()
    assert calls == ["https://example.org"]

    answer[0] = True
    page.acceptNavigationRequest(
        QUrl.fromLocalFile(str(other)),
        QWebEnginePage.NavigationType.NavigationTypeLinkClicked,
        True,
    )
    QApplication.processEvents()
    added = [w for w in top_windows() if w not in before]
    assert len(added) == 1
    qtbot.addWidget(added[0])
    assert added[0].document.path == other
    assert window.document.path == start
    assert calls == ["https://example.org"]


def test_switching_renderer_keeps_the_link_handler(qtbot, tmp_path):
    if not web_engine_available():
        pytest.skip("QtWebEngine is not installed")
    start = tmp_path / "start.md"
    start.write_text("# Start\n", encoding="utf-8")
    window = make_window(qtbot, start)
    assert window.viewer._link_handler == window._handle_link

    window.actions.web_renderer.trigger()
    QApplication.processEvents()
    assert window.viewer._page.link_handler == window._handle_link

    window.actions.web_renderer.trigger()
    QApplication.processEvents()
    assert window.viewer._link_handler == window._handle_link


def test_web_backend_scrolls_to_heading_anchor_on_open(qtbot, tmp_path):
    if not web_engine_available():
        pytest.skip("QtWebEngine is not installed")

    body = "\n\n".join(f"Paragraph {i} " + "text " * 30 for i in range(80))
    doc = tmp_path / "api.md"
    doc.write_text(f"# API\n\n{body}\n\n## Target Heading\n\n{body}\n", encoding="utf-8")
    window = make_window(qtbot, doc, renderer="web")
    view = window.viewer
    view.set_markdown(doc.read_text(encoding="utf-8"), anchor="target-heading")

    seen = []

    def scrolled_past_top() -> bool:
        _poll_scroll_y(view, seen)
        return bool(seen) and seen[-1] > 0

    qtbot.waitUntil(scrolled_past_top, timeout=5000)


def test_web_failed_load_keeps_the_pending_anchor(qtbot):
    if not web_engine_available():
        pytest.skip("QtWebEngine is not installed")
    from HeinoReader.viewer.web import WebMarkdownView

    view = WebMarkdownView()
    qtbot.addWidget(view)
    view.set_markdown("# Title\n\n## Sec\n", anchor="sec")

    # Rejected link navigations emit loadFinished(False) and must not
    # consume the anchor waiting for the real document load.
    view.loadFinished.emit(False)

    assert view._pending_anchor == "sec"


def test_web_load_without_pending_anchor_is_a_noop(qtbot):
    if not web_engine_available():
        pytest.skip("QtWebEngine is not installed")
    from HeinoReader.viewer.web import WebMarkdownView

    view = WebMarkdownView()
    qtbot.addWidget(view)
    view.set_markdown("# Title\n")

    view._apply_pending_anchor(True)

    assert view._pending_anchor is None


def _poll_scroll_y(view, seen) -> None:
    from PySide6.QtWebEngineCore import QWebEngineScript

    view.page().runJavaScript(
        "window.scrollY;",
        QWebEngineScript.ScriptWorldId.ApplicationWorld,
        lambda value: seen.append(value or 0),
    )
