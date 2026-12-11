"""Host names: taking one out of a URL, decoding it, and splitting it at the
public suffix with the bundled Public Suffix List."""

from __future__ import annotations

from dataclasses import dataclass

from . import _data
from ._data import casefold, nfd

#: Longest input looked at when searching for the host of a URL, in
#: characters. A host sits at the start of a URL; nothing past this is read.
MAX_INPUT_CHARS = 4096

#: Longest host accepted, in characters. DNS allows 253.
MAX_HOST_CHARS = 255

_DOTS = str.maketrans("。．｡", "...")

# Rust's char::is_whitespace: the White_Space property.
_WHITE_SPACE = frozenset(
    "\t\n\x0b\x0c\r \x85\xa0        "
    "        　"
)


def is_white_space(ch: str) -> bool:
    return ch in _WHITE_SPACE


def _is_control(ch: str) -> bool:
    cp = ord(ch)
    return cp < 0x20 or 0x7F <= cp < 0xA0


@dataclass
class Host:
    #: Labels as a person reads them: lower-case, punycode decoded.
    labels: list[str]
    #: The same labels with the capitals they were written with.
    written: list[str]
    #: True when a label holds non-ASCII characters (written so or decoded).
    idn: bool
    #: Index of the label that starts the registrable domain, or None when
    #: the host is a public suffix itself.
    registrable: int | None
    #: True when the public suffix comes from the private section of the list.
    private_suffix: bool

    def join(self, start: int) -> str:
        return ".".join(self.labels[start:])

    def registrable_domain(self) -> str | None:
        return None if self.registrable is None else self.join(self.registrable)

    def suffix(self) -> str:
        if self.registrable is None:
            return self.join(0)
        return self.join(self.registrable + 1)

    def ascii(self) -> str | None:
        out = []
        for label in self.labels:
            if label.isascii():
                out.append(label)
            else:
                try:
                    out.append("xn--" + label.encode("punycode").decode("ascii"))
                except (UnicodeError, ValueError):
                    return None
        return ".".join(out)


def canonical(domain: str) -> str:
    """The key a domain is compared by: lower-case, Normalization Form D."""
    return nfd(domain)


def _authority(text: str) -> str:
    rest = text
    at = rest.find("://")
    if at >= 0:
        scheme = rest[:at]
        valid = (
            bool(scheme)
            and scheme[0].isascii()
            and scheme[0].isalpha()
            and all(c.isascii() and (c.isalnum() or c in "+-.") for c in scheme[1:])
        )
        if valid:
            rest = rest[at + 3 :]
    elif rest.startswith("//"):
        rest = rest[2:]
    end = len(rest)
    for i, ch in enumerate(rest):
        if ch in "/?#\\":
            end = i
            break
    return rest[:end]


def _strip_input(text: str) -> str:
    return text.strip()[:MAX_INPUT_CHARS]


def userinfo_host(text: str) -> Host | None:
    """The user information of a URL ("user:password" before an "@"), when it
    reads as a host name itself."""
    text = _strip_input(text)
    authority = _authority(text)
    at = authority.rfind("@")
    if at < 0:
        return None
    user = authority[:at]
    # A scheme-less "name@host" is an e-mail address, not a disguised URL.
    if "//" not in text:
        return None
    first = user
    for i, ch in enumerate(user):
        if ch in ":@":
            first = user[:i]
            break
    return parse(first)


def _host_part(text: str) -> str | None:
    rest = _authority(_strip_input(text))
    at = rest.rfind("@")
    if at >= 0:
        rest = rest[at + 1 :]
    if rest.startswith("["):
        return None  # an IPv6 address
    at = rest.rfind(":")
    if at >= 0 and all(c in "0123456789" for c in rest[at + 1 :]):
        rest = rest[:at]  # a port
    host = rest.translate(_DOTS).rstrip(".")
    if not host or len(host) > MAX_HOST_CHARS:
        return None
    return host


def _not_in_a_host(ch: str) -> bool:
    return ch in _WHITE_SPACE or _is_control(ch) or ch in ":/\\?#@[]%"


def _decode_punycode(body: str) -> str | None:
    if not body.isascii():
        return None
    try:
        out = body.encode("ascii").decode("punycode")
    except (UnicodeError, ValueError, OverflowError, IndexError):
        return None
    if any(0xD800 <= ord(c) <= 0xDFFF for c in out):
        return None
    return out


def parse(text: str) -> Host | None:
    """Parses a host name or a URL. None when there is no host name in it."""
    host = _host_part(text)
    if host is None:
        return None
    labels: list[str] = []
    written: list[str] = []
    idn = False
    for raw in host.split("."):
        if not raw or any(_not_in_a_host(c) for c in raw):
            return None
        if raw[:4].isascii() and raw[:4].lower() == "xn--":
            decoded = _decode_punycode(raw[4:])
            if decoded is None:
                return None
            as_written = decoded
        else:
            as_written = raw
        label = casefold(as_written)
        if not label or any(c == "." or _not_in_a_host(c) for c in label):
            return None
        idn = idn or not label.isascii()
        labels.append(label)
        written.append(as_written)
    if not labels:
        return None
    if all(c in "0123456789" for c in labels[-1]):
        return None  # an IPv4 address
    suffix_at, private_suffix = _suffix_start(labels)
    return Host(labels, written, idn, suffix_at - 1 if suffix_at > 0 else None, private_suffix)


def _suffix_start(labels: list[str]) -> tuple[int, bool]:
    """Index of the first label of the public suffix, and whether the rule
    that decided it is from the private section of the list."""
    _, deepest, rules = _data.public_suffixes()
    n = len(labels)
    normalized = [nfd(label) for label in labels]

    def tail(i: int) -> str:
        return ".".join(normalized[i:])

    for i in range(max(0, n - deepest), n):
        flags = rules.get(tail(i), 0)
        if flags & 4:
            return min(i + 1, n - 1), bool(flags & 8)
        if i + 1 < n:
            parent = rules.get(tail(i + 1), 0)
            if parent & 2:
                return i, bool(parent & 8)
        if flags & 1:
            return i, bool(flags & 8)
    return n - 1, False


def known_suffix(host: Host) -> bool:
    """True when the suffix is named by a rule of the list, not just the
    fallback "the last label"."""
    _, _, rules = _data.public_suffixes()
    suffix = canonical(host.suffix())
    if rules.get(suffix, 0) & 1:
        return True
    _, dot, parent = suffix.partition(".")
    return bool(dot) and bool(rules.get(parent, 0) & 2)
