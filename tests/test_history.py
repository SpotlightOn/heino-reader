"""Tests for the recent-files history and its menu entries."""

from __future__ import annotations

from pathlib import Path

from HeinoReader.history import FILES_KEY, LIMIT_KEY, RecentHistory, _label
from HeinoReader.settings import Settings
from HeinoReader.window import ViewerWindow


def make_docs(tmp_path: Path, count: int) -> list[Path]:
    docs = []
    for index in range(count):
        doc = tmp_path / f"doc{index}.md"
        doc.write_text(f"# Doc {index}\n", encoding="utf-8")
        docs.append(doc)
    return docs


def menu_entries(window: ViewerWindow) -> list[list[str]]:
    """The submenu entries, split into their lines."""
    return [action.text().split("\n") for action in window.history.menu.actions()]


def menu_names(window: ViewerWindow) -> list[str]:
    """The file name of each entry, without its ``../folder/`` prefix."""
    return [lines[0].rsplit("/", 1)[-1] for lines in menu_entries(window)]


def test_the_menu_starts_empty(qtbot):
    window = ViewerWindow()
    qtbot.addWidget(window)

    assert window.history.paths() == []
    assert menu_names(window) == ["No recent files"]
    assert not window.history.menu.actions()[0].isEnabled()


def test_the_four_last_opened_files_are_listed(qtbot, tmp_path):
    docs = make_docs(tmp_path, 5)
    window = ViewerWindow()
    qtbot.addWidget(window)
    for doc in docs:
        assert window.open(doc)

    assert window.history.paths() == list(reversed(docs[1:]))
    assert menu_names(window) == ["doc4.md", "doc3.md", "doc2.md", "doc1.md"]
    assert window.history.menu.actions()[0].toolTip() == str(docs[4])


def test_reopening_a_file_moves_it_to_the_front(qtbot, tmp_path):
    docs = make_docs(tmp_path, 3)
    window = ViewerWindow()
    qtbot.addWidget(window)
    for doc in docs:
        window.open(doc)
    window.open(docs[1])

    assert window.history.paths() == [docs[1], docs[2], docs[0]]
    assert window.open(docs[1])  # opening the current file again still works
    assert window.history.paths() == [docs[1], docs[2], docs[0]]


def test_the_history_survives_a_restart(qtbot, tmp_path):
    docs = make_docs(tmp_path, 2)
    first = ViewerWindow()
    qtbot.addWidget(first)
    for doc in docs:
        first.open(doc)

    second = ViewerWindow()
    qtbot.addWidget(second)

    assert second.history.paths() == list(reversed(docs))
    assert menu_names(second) == ["doc1.md", "doc0.md"]


def test_clicking_an_entry_opens_that_file(qtbot, tmp_path):
    docs = make_docs(tmp_path, 2)
    window = ViewerWindow()
    qtbot.addWidget(window)
    for doc in docs:
        window.open(doc)

    window.history.menu.actions()[1].trigger()

    assert window.document.path == docs[0]


def test_an_entry_whose_file_is_gone_is_dropped(qtbot, tmp_path):
    docs = make_docs(tmp_path, 2)
    window = ViewerWindow()
    qtbot.addWidget(window)
    for doc in docs:
        window.open(doc)
    docs[1].unlink()

    window.history.menu.actions()[0].trigger()

    assert window.history.paths() == [docs[0]]
    assert menu_names(window) == ["doc0.md"]


def test_the_number_of_entries_can_be_configured(qtbot, tmp_path):
    Settings().set_string(LIMIT_KEY, "2")
    docs = make_docs(tmp_path, 3)
    window = ViewerWindow()
    qtbot.addWidget(window)
    for doc in docs:
        window.open(doc)

    assert window.history.paths() == [docs[2], docs[1]]
    assert menu_names(window) == ["doc2.md", "doc1.md"]


def test_a_smaller_limit_shrinks_the_menu(qtbot, tmp_path):
    """A limit lowered after the fact applies to the stored list too."""
    docs = make_docs(tmp_path, 4)
    window = ViewerWindow()
    qtbot.addWidget(window)
    for doc in docs:
        window.open(doc)

    Settings().set_string(LIMIT_KEY, "2")
    window.history.refresh()

    assert window.history.paths() == [docs[3], docs[2]]
    assert menu_names(window) == ["doc3.md", "doc2.md"]


def test_an_absurd_limit_still_keeps_one_entry(qtbot, tmp_path):
    Settings().set_string(LIMIT_KEY, "0")
    doc = make_docs(tmp_path, 1)[0]
    window = ViewerWindow()
    qtbot.addWidget(window)
    window.open(doc)

    assert window.history.paths() == [doc]


def test_an_unreadable_file_is_not_remembered(qtbot, tmp_path):
    window = ViewerWindow()
    qtbot.addWidget(window)

    assert not window.open(tmp_path / "missing.md")
    assert window.history.paths() == []


def test_paths_with_commas_are_stored_whole(qtbot, tmp_path):
    doc = tmp_path / "a, b.md"
    doc.write_text("# Title\n", encoding="utf-8")
    window = ViewerWindow()
    qtbot.addWidget(window)
    window.open(doc)

    assert Settings().get_string_list(FILES_KEY) == [str(doc)]
    assert window.history.paths() == [doc]


def test_an_entry_is_the_last_two_path_components(qtbot, tmp_path):
    """Same-named files stay apart, and the file name appears once."""
    doc = tmp_path / "deep" / "nested" / "README.md"
    doc.parent.mkdir(parents=True)
    doc.write_text("# Readme\n", encoding="utf-8")
    window = ViewerWindow()
    qtbot.addWidget(window)
    window.open(doc)

    assert menu_entries(window) == [["../nested/README.md"]]
    assert window.history.menu.actions()[0].toolTip() == str(doc)


def test_the_label_keeps_the_folder_and_the_name():
    assert _label(Path("/home/pi/PROG/wp-info.md")) == "../PROG/wp-info.md"
    assert (
        _label(Path("/home/pi/PROG/ESP32/ESP32-C3/README.md"))
        == "../ESP32-C3/README.md"
    )
    # A file in the root has no folder to point at.
    assert _label(Path("/README.md")) == "README.md"


def test_the_history_can_be_built_without_a_window(qtbot):
    history = RecentHistory(Settings(), None, lambda path: path)
    qtbot.addWidget(history.menu)

    assert history.paths() == []
    assert history.limit == 4
