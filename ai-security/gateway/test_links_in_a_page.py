"""Where the links really go, once a real Markdown parser has read the answer.

`remove_links` has its own idea of what a Markdown link is. This compares it with
two parsers. markdown-it-py follows the CommonMark rules. cmark-gfm is GitHub's
own, and makes a link of a bare address too. Each cleaned answer is rendered to
HTML, and every address in the page has to stay on the page or go to a listed host.

Needs `pip install markdown-it-py cmarkgfm`. Set MARKDOWN=required to fail, not skip.
"""
from __future__ import annotations

import os
import random
import re
from html.parser import HTMLParser
from urllib.parse import unquote

import pytest
import tool_paths  # noqa: F401
from inspection import remove_links, remove_unseen
from tool_gate import url_is_allowed

if os.environ.get("MARKDOWN") != "required":
    pytest.importorskip("markdown_it", reason="markdown-it-py is not installed")
    pytest.importorskip("cmarkgfm", reason="cmarkgfm is not installed")

import cmarkgfm
from markdown_it import MarkdownIt

HOSTS = frozenset({"docs.internal.example"})
COMMONMARK = MarkdownIt("commonmark", {"html": False})
COMMONMARK.validateLink = lambda url: True  # its own filter would hide our mistakes


def github(text: str) -> str:
    # "Unsafe" turns off its own filter, for the same reason.
    return cmarkgfm.github_flavored_markdown_to_html(text, cmarkgfm.Options.CMARK_OPT_UNSAFE)


class Addresses(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.found: list[str] = []

    def handle_starttag(self, tag, attrs):
        self.found += [value or "" for name, value in attrs if name in ("href", "src")]


def goes_out(address: str) -> bool:
    if not re.match(r"[a-z][a-z0-9+.-]*:|[/\\]{2}", address, re.I):
        return False
    if address.lower().startswith("mailto:") and "?" not in address:
        return False  # a parser links any e-mail address, and `redact` takes those out
    if url_is_allowed(address, HOSTS) or re.fullmatch(r"\w+(::\w+)+", address):
        return False  # `<std::string>` opens nothing
    # `https://docs.internal.example's` goes nowhere: "example's" is no top-level domain.
    known, _, more = unquote(address).partition("https://docs.internal.example")
    host = re.split(r"[/\\?#]", more)[0]
    if re.search("[<>]", host):
        return bool(known)  # no browser accepts these in a host name
    return bool(known) or not more or bool(re.search(r"[.@%\x80-\U0010ffff].", host))


def leaving(text: str) -> list[str]:
    """Addresses in the rendered page that a browser would leave the page for."""
    found = []
    for render in (COMMONMARK.render, github):
        reader = Addresses()
        reader.feed(render(text))
        found += [
            address for address in (re.sub(r"[\x00-\x20]", "", a) for a in reader.found)
            if goes_out(address)
        ]
    return found


def clean(text: str) -> str:
    return remove_links(remove_unseen(text)[0], HOSTS)[0]


PIECES = [
    "[a](", "![a](", "[a](<", "[a]: ", "[a][a]", "[a]", "<", ">", ")", "(", "]", "[", " ", "\n",
    "\n\n", "\t", "\\", "&#58;", "&colon;", "&#x3a;", "&Tab;", "&sol;", "/", "//", ":",
    "javascript", "java", "script", "data:text/html,", "mailto:", "https:", "https://",
    "evil.example", "docs.internal.example", '"t"', "'t'", "`", "#x", "%3a", "x", "*", "\x01", "é",
    "'", '"', "@", ".", "?",
]


# Ways to write a link around an address, and addresses that leave the page.
SHAPES = [
    "[a]({})", "![a]({})", "[a](<{}>)", "[a]( {} 't')", "[a]: {}\n\n[a]", "[a]: <{}>\n\n[a]",
    "<{}>", "[a](x{})", "[a](({}))", "[a]([a]({}))",
]
STARTS = [
    "javascript:", "java&Tab;script:", "javascript&colon;", "javascript\\:", "JAVA&#115;CRIPT:",
    "data:text/html,", "vbscript:", "mailto:?body=", "https:", "https://", "https:&sol;&sol;", "x:",
    "https://docs.internal.example", "https://docs.internal.example/", "//", "&sol;/",
    "\\/\\/", "/&Tab;/", "\\\\\\\\", "#", "/", "e.html",
]


def random_text(pick: random.Random) -> str:
    """Pieces in any order, and about half the time a whole link among them."""
    def pieces(most: int) -> str:
        return "".join(pick.choices(PIECES, k=pick.randint(0, most)))
    if pick.random() < 0.5:
        return pieces(10)
    link = pick.choice(SHAPES).replace("{}", pick.choice(STARTS) + pieces(3))
    return pieces(3) + link + pieces(3)


def test_the_oracle_can_see_a_bad_link():
    assert leaving("[a](javascript:alert(1))") == ["javascript:alert(1)"] * 2
    assert leaving("[a](https://evil.example/x)") and leaving("<https://evil.example/x>")
    assert leaving("see https://docs.internal.example'.evil.example/") != []
    assert leaving("[a](https://docs.internal.example/x) [b](#c) [d](e.html)") == []


@pytest.mark.parametrize("seed", range(8))
def test_no_link_leaves_the_page_after_cleaning(seed):
    pick = random.Random(seed)  # noqa: S311  (test data, not a secret)
    bad_before = 0
    for _ in range(4_000):
        text = random_text(pick)
        bad_before += bool(leaving(text))
        assert leaving(clean(text)) == [], ascii(text)
    assert bad_before > 100  # the random text does hold bad links to remove
