"""Turns the text of a public web page into a small PDF, so the normal intake can read it.

Used when a regulator's page carries the circular as text but does not hand the linked PDF to
programs. Only the page we were openly given is read. Nothing is done to get past a block.
"""

from __future__ import annotations

import html
import re
from html.parser import HTMLParser

import pymupdf

MIN_WORDS = 120
MAX_CHARS = 3_000_000  # a page larger than this is not a circular
MAX_DEPTH = 100
MAX_WORDS = 40_000
_BREAK = "#break"
_SKIP = frozenset({"script", "style", "noscript", "template", "svg", "select", "head", "iframe"})
_VOID = frozenset(
    "area base br col embed hr img input link meta param source track wbr".split()  # noqa: SIM905
)
_BLOCK = frozenset(
    "p div tr li ul ol table section article h1 h2 h3 h4 h5 h6 br hr dt dd form center".split()  # noqa: SIM905
)

_IMPLIED = frozenset({"li", "p", "td", "th", "tr", "dt", "dd"})
_CONTAINERS = frozenset({"ul", "ol", "table", "div", "dl", "section", "article"})


class _Node:
    __slots__ = ("tag", "parent", "items", "own", "total", "depth")

    def __init__(self, tag: str, parent: _Node | None) -> None:
        self.tag, self.parent = tag, parent
        self.items: list[_Node | str] = []
        self.depth: int = parent.depth + 1 if parent else 0
        self.own = 0  # letters outside links, in this node and below
        self.total = 0  # the same, with link text


class _Tree(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = self.node = _Node("root", None)
        self.nodes = [self.root]
        self.skip = 0
        self.link = False

    def handle_starttag(self, tag, attrs):
        if tag in _SKIP:
            self.skip += 1
        if self.skip:
            return
        self.link = tag == "a" or (self.link and tag not in _BLOCK)
        if tag in _IMPLIED:
            self._close_open(tag)
        child = _Node(tag, self.node)
        self.node.items.append(child)
        self.nodes.append(child)
        if tag not in _VOID and child.depth < MAX_DEPTH:
            self.node = child

    def _close_open(self, tag: str) -> None:
        """A new <li>, <p>, <td> or <tr> ends the open one, unless a container is between."""
        at: _Node | None = self.node
        while at is not None and at.tag not in _CONTAINERS:
            if at.tag == tag and at.parent is not None:
                self.node = at.parent
                return
            at = at.parent

    def handle_startendtag(self, tag, attrs):
        if not self.skip and tag not in _SKIP:
            self.node.items.append(_Node(tag, self.node))

    def handle_endtag(self, tag):
        if tag in _SKIP:
            self.skip = max(0, self.skip - 1)
            return
        if self.skip:
            return
        if tag == "a":
            self.link = False
        at: _Node | None = self.node
        while at is not None and at.tag != tag:
            at = at.parent
        if at is not None and at.parent is not None:
            self.node = at.parent

    def handle_data(self, data):
        if self.skip or not data.strip():
            return
        self.node.items.append(data)
        size = len(data.strip())
        path = []
        at: _Node | None = self.node
        while at is not None:
            path.append(at)
            at = at.parent
        for node in path:
            node.total += size
            if not self.link:
                node.own += size


def _lines(root: _Node) -> list[str]:
    out = [""]
    stack: list[_Node | str] = [root]
    while stack:
        item = stack.pop()
        if isinstance(item, str):
            out[-1] += " " + item if out[-1] else item
            continue
        if item.tag in _BLOCK or item.tag == _BREAK:
            if out[-1]:
                out.append("")
            if item.items:
                stack.append(_Node(_BREAK, None))
        stack.extend(reversed(item.items))
    return [line for raw in out if (line := re.sub(r"\s+", " ", raw).strip())]


def main_text(page: str) -> list[str]:
    """The lines of the part of the page that holds most of its running text."""
    tree = _Tree()
    tree.feed(page)
    tree.close()
    want = tree.root.own * 0.8
    # Nodes are in document order, so the last one that still holds 80% is the innermost.
    best = [n for n in tree.nodes if n.own >= want][-1]
    # Step out to take in the number, date and signature, but stop before the menus.
    while best.parent is not None and best.parent.total <= best.total * 1.25:
        best = best.parent
    return _lines(best)


def page_as_pdf(page: str, url: str) -> bytes | None:
    """A PDF of the page's main text, or None when it is too short or too long."""
    if len(page) > MAX_CHARS:
        return None
    lines = main_text(page)
    if not MIN_WORDS <= sum(len(line.split()) for line in lines) <= MAX_WORDS:
        return None
    body = "".join(f"<p>{html.escape(line)}</p>" for line in lines)
    story = pymupdf.Story(html=f"<body>{body}</body>", user_css="p {font-size: 11px;}")
    page_box = pymupdf.paper_rect("a4")
    box = page_box + (54, 54, -54, -54)
    doc = story.write_with_links(lambda _n, _filled: (page_box, box, None))
    doc.set_metadata({"title": "Text of a public web page", "subject": url})
    return doc.tobytes(no_new_id=True, garbage=3, deflate=True)
