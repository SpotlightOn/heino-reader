"""Classify clicked links: another document window, an anchor or external."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QUrl

from .files import MARKDOWN_SUFFIXES, rejection_reason

LINK_ANCHOR = "anchor"
LINK_MARKDOWN = "markdown"
LINK_MISSING = "missing"
LINK_EXTERNAL = "external"


@dataclass(frozen=True)
class LinkTarget:
    kind: str
    url: QUrl
    path: Path | None = None
    reason: str = ""
    fragment: str = ""


def classify_link(url: QUrl, base_dir: Path | None = None) -> LinkTarget:
    """Classify ``url`` as markdown, missing markdown, in-page anchor or external."""
    if not url.isValid() or not url.toString():
        return LinkTarget(LINK_ANCHOR, url)
    scheme = url.scheme().lower()
    # Fragment links resolve against an about:blank or file:// directory base
    # in the web backend, so they can arrive as file:///dir/#chapter.
    if url.hasFragment() and (
        scheme in ("", "file")
        and (not url.path() or url.path().endswith("/"))
        or scheme == "about"
        and url.toString().startswith("about:blank")
    ):
        return LinkTarget(LINK_ANCHOR, url, fragment=url.fragment())
    if scheme == "file":
        return _local_target(Path(url.toLocalFile()), url, url.fragment())
    if scheme:
        return LinkTarget(LINK_EXTERNAL, url)
    if url.host() or url.authority():
        return LinkTarget(LINK_EXTERNAL, url)
    relative = url.path()
    if not relative:
        return LinkTarget(LINK_ANCHOR, url, fragment=url.fragment())
    if relative.startswith("/"):
        candidate = Path(relative)
    elif base_dir is not None:
        candidate = base_dir / relative
    else:
        return LinkTarget(LINK_EXTERNAL, url)
    candidate = candidate.resolve()
    return _local_target(candidate, url, url.fragment())


def _local_target(path: Path, url: QUrl, fragment: str) -> LinkTarget:
    if path.suffix.lower() not in MARKDOWN_SUFFIXES:
        return LinkTarget(LINK_EXTERNAL, url)
    reason = rejection_reason(path)
    if reason is not None:
        return LinkTarget(LINK_MISSING, url, path, reason, fragment)
    return LinkTarget(LINK_MARKDOWN, url, path, fragment=fragment)
