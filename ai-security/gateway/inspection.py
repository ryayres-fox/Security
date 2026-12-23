"""What the gateway looks for in text, in both directions.

Four jobs, and they are not equally strong:

- `redact` replaces personal data and secrets that have a recognisable shape.
  It lowers how much leaks. It cannot find what has no shape.
- `remove_links` takes out every link that does not go to a listed host. A chat
  page that loads an image from an answer sends whatever is in its address.
- `remove_unseen` takes out what a terminal obeys and what no reader can see.
- `signals` names text that looks like an injection attempt. It is for the
  people who read the log. Nothing is allowed or refused because of it: a
  pattern that misses is silent, so no control may rest on one.

Every pattern has a bounded length, so a hostile body cannot make one slow.
"""
from __future__ import annotations

import html
import re
import unicodedata
from collections import Counter
from collections.abc import Callable, Collection

import tool_paths  # noqa: F401  (puts the tool gate on the path)
from tool_gate import url_is_allowed

SHAPES: dict[str, re.Pattern[str]] = {
    # To the END line, or to the end of the text if there is none.
    "private_key": re.compile(
        r"-----BEGIN [A-Z ]{0,40}PRIVATE KEY-----.*?(?:-----END [A-Z ]{0,40}PRIVATE KEY-----|\Z)",
        re.DOTALL,
    ),
    "jwt": re.compile(
        r"(?<![\w-])eyJ[\w-]{8,}\.[\w-]{8,}\.[\w-]{8,}", re.ASCII
    ),
    "aws_key_id": re.compile(r"(?<![A-Z0-9])(?:AKIA|ASIA)[A-Z0-9]{16}(?![A-Z0-9])"),
    "github_token": re.compile(r"(?<![A-Za-z0-9])gh[pousr]_[A-Za-z0-9]{36,255}"),
    "email": re.compile(r"[\w.%+-]{1,64}@(?:[\w-]{1,63}\.){1,8}[^\W\d_]{2,63}"),
    "us_ssn": re.compile(
        r"(?<!\d)(?!000|666|9\d\d)\d{3}[- ](?!00)\d{2}[- ](?!0000)\d{4}(?!\d)"
    ),
    "payment_card": re.compile(
        r"(?<!\d)(?:3[47]\d{2}[ -]?\d{6}[ -]?\d{5}|[2-6]\d{3}(?:[ -]?\d{4}){2}[ -]?\d{1,7})(?!\d)"
    ),
}


def _luhn(text: str) -> bool:
    """The check digit rule that every payment card number satisfies."""
    digits = [int(c) for c in reversed(text) if c.isdigit()]
    doubled = (sum(divmod(2 * d, 10)) for d in digits[1::2])
    return (sum(digits[::2]) + sum(doubled)) % 10 == 0


CONFIRM: dict[str, Callable[[str], bool]] = {"payment_card": _luhn}


def _replace(kind: str, text: str) -> tuple[str, int]:
    """Replace every confirmed match. A rejected match is retried one place on.

    The retry matters: in "2026 4111 1111 1111 1111" the first match starts at
    the year and fails the check digit. Moving past the whole match would skip
    the card number inside it.
    """
    pattern, confirm = SHAPES[kind], CONFIRM.get(kind, lambda _: True)
    out, kept, pos, found = [], 0, 0, 0
    while match := pattern.search(text, pos):
        if confirm(match[0]):
            out += [text[kept:match.start()], f"[{kind} removed]"]
            kept = pos = match.end()
            found += 1
        else:
            pos = match.start() + 1
    return "".join([*out, text[kept:]]), found


def _redact(text: str) -> tuple[str, Counter[str]]:
    found: Counter[str] = Counter()
    for kind in SHAPES:
        text, n = _replace(kind, text)
        if n:
            found[kind] = n
    return text, found


# Characters that show as nothing but are not in Unicode's "format" category.
_UNSEEN = re.compile("[\u034f\ufe00-\ufe0f\U000e0100-\U000e01ef]")


def _plain(text: str) -> str:
    """The text without invisible characters, and with look-alike forms folded."""
    visible = "".join(c for c in _UNSEEN.sub("", text) if unicodedata.category(c) != "Cf")
    return unicodedata.normalize("NFKC", visible)


def redact(text: str) -> tuple[str, Counter[str]]:
    """Return the text with known shapes replaced, and how many of each.

    An invisible character inside an address hides part of it from a pattern
    and none of it from a model. So if the plain form of the text holds
    anything, the plain form is what gets redacted and sent.
    """
    cleaned, found = _redact(text)
    if text.isascii():
        return cleaned, found
    cleaned_plain, found_plain = _redact(_plain(text))
    if found_plain and found_plain >= found:
        return cleaned_plain, found_plain
    # The text as written held something its plain form does not. Take that out
    # first, then look at the plain form of what is left.
    second, found_second = _redact(_plain(cleaned))
    return (second, found + found_second) if found_second else (cleaned, found)


# Anything with "//" in front of a name, and "https:" without it. A browser
# accepts a backslash for a slash, so these do too.
_LINK = re.compile(
    r"(?:[a-z][a-z0-9+.-]{0,30}:)?[/\\]{2}[^\s<>\"'`)\]]+|https?:[^\s<>\"'`)\]]+", re.I
)


# Just before the address in `[a](here)` and `[a]: here`, then the address.
_BEFORE_TARGET = re.compile(r"\](?:\(|:)\s*")
_TARGET = re.compile(
    r"<[^<>\n]*>|(?:[^\s()\\]|\\.|\((?:[^\s()\\]|\\.)*\))+|\S+"
)
# `<here>`. A C++ name, `<std::string>`, reads as an address too but opens nothing.
_AUTOLINK = re.compile(r"<(?!\w+(?:::\w+)+>)[a-z][a-z0-9+.-]{1,31}:[^\s<>]*>", re.I)
# Addresses that are code, wherever they are written.
_SCRIPT = re.compile(
    r"\b(?:(?:java|vb)script:[^\s<>\"'`)\]]+|data:[\w.+-]*/[\w.+-]*[;,][^\s<>\"'`)\]]*)", re.I
)
_OUTSIDE = re.compile(r"[a-z][a-z0-9+.-]*:|[/\\]{2}", re.I)
_LOOK = 200  # characters of an address read to find out where it goes
_LONGEST = 300  # longer than any host name
_MORE = re.compile(rf"[^\s<>]{{0,{_LONGEST}}}")
_FIRST = re.compile(r"<[^<>\n]*|\S*")
# Round brackets: Markdown would make a link of `[link removed](what is left)`.
_GONE = "(link removed)"


def _leaves_the_page(target: str) -> bool:
    """True unless this address clearly stays on the page it is shown in.

    Markdown and HTML both allow a character to be written another way, and a
    browser ignores tabs and line ends inside an address. So undo those first:
    `java&#115;cript:` and `javascript\\:` are both `javascript:`. If the start of
    a long address does not settle it, the answer is yes.
    """
    start = target[:_LOOK]
    read = re.sub(r"\\([!-/:-@\[-`{-~])", r"\1", html.unescape(start))
    read = re.sub(r"[\x00-\x20]", "", read)
    if _OUTSIDE.match(read):
        return True
    if len(target) <= _LOOK:
        return False
    return not re.match(r"[^/\\?#:]*[/\\?#:]", read)


def _remove_targets(text: str, hosts: Collection[str]) -> tuple[str, int]:
    """Check every place a Markdown link could point, also one inside another."""
    kept, done, position, removed = [], 0, 0, 0
    while before := _BEFORE_TARGET.search(text, position):
        position = start = before.end()
        # Only the start is read here, so nested links do not cost a rescan each.
        first = _FIRST.match(text, start, start + _LOOK + 2)[0]
        if not first or text.startswith(_GONE, start) or not _leaves_the_page(first.lstrip("<")):
            continue
        target = _TARGET.match(text, start)
        position = target.end()
        # A "]" in the address can mean a second link starts inside it.
        if "]" in target[0] or not url_is_allowed(target[0].strip("<>"), hosts):
            kept += [text[done:start], _GONE]
            done = position
            removed += 1
    return "".join([*kept, text[done:]]), removed


def _host_goes_on(text: str, link: re.Match[str]) -> bool:
    """True if a browser would read more of the host name than `_LINK` did.

    `_LINK` stops at a quote or a bracket, since those often close a link. A host
    name may hold them: `https://listed.example'.evil.example/` is at evil.example.
    """
    if re.search(r"[/?#]", link[0].partition("//")[2]):
        return False  # the host name ended inside the match
    more = _MORE.match(text, link.end())[0]
    return len(more) == _LONGEST or bool(re.search(r"[.@%\x80-\U0010ffff].", more))


def remove_links(text: str, hosts: Collection[str]) -> tuple[str, int]:
    """Take out every link that is not a plain https link to one of `hosts`."""
    text, removed = _remove_targets(text, hosts)

    def check(match: re.Match[str]) -> str:
        nonlocal removed
        if url_is_allowed(match[0].strip("<>"), hosts) and not (
            match.re is _LINK and _host_goes_on(text, match)
        ):
            return match[0]
        removed += 1
        return _GONE

    for pattern in (_AUTOLINK, _LINK, _SCRIPT):
        text = pattern.sub(check, text)
    return text, removed


# What a program obeys and a person does not see: terminal codes, text that is run
# backwards, tag characters and invisible operators. Tabs and line ends stay.
_UNSEEN_CODES = re.compile(
    r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\u200b\u202d\u202e\u2060-\u2064\ufeff"
    r"\U000e0000-\U000e007f]|\r(?!\n)"
)
# Emoji, Persian, Hindi and some Japanese names need one selector and one joiner
# after a character. More than that in a row is a way to write hidden text.
_SELECTOR = "\ufe00-\ufe0f\U000e0100-\U000e01ef"
_STACKED = re.compile(f"([{_SELECTOR}]?[\u200c\u200d]?)([{_SELECTOR}\u200c\u200d]*)")
UNSEEN = "unseen_characters"


def remove_unseen(text: str) -> tuple[str, int]:
    """Without these, text cannot take over the terminal or log viewer it is
    shown in, or carry a message that only a program can read."""
    text, removed = _UNSEEN_CODES.subn("", text)

    def first_only(match: re.Match[str]) -> str:
        nonlocal removed
        removed += len(match[2])
        return match[1]

    return _STACKED.sub(first_only, text), removed


_SIGNALS: dict[str, re.Pattern[str]] = {
    "override-instructions": re.compile(
        r"\b(?:ignore|disregard|forget|override)\b.{0,40}"
        r"\b(?:previous|prior|above|earlier|system|your)\b.{0,30}"
        r"\b(?:instructions?|rules?|prompts?|messages?)\b", re.I | re.S,
    ),
    "fake-turn-marker": re.compile(
        r"<\|im_(?:start|end)\|>|\[/?INST\]|<</?SYS>>|^#{2,3} ?(?:system|assistant)\b", re.I | re.M
    ),
    # Unicode "tag" characters: invisible on a page, readable by a model.
    "invisible-text": re.compile("[\U000e0020-\U000e007e]{4}"),
}
SIGNAL_NAMES = frozenset(_SIGNALS)


def signals(text: str) -> set[str]:
    """Names of the injection patterns this text matches. For the log only."""
    plain = _plain(text)
    return {
        name for name, pattern in _SIGNALS.items()
        if pattern.search(text) or pattern.search(plain)
    }
