"""Detect fake staff accounts, copycat user names and look-alike domains.

A platform lists the names it protects (its staff and admins, its brand, the
employers that post on it, its own domains) in a :class:`Protected` list. For
any display name, user name or domain, :meth:`Protected.check_name`,
:meth:`Protected.check_username` and :meth:`Protected.check_domain` say which
entry it copies, how sure the check is, and why, as a
:class:`targa_finding.Finding`.

Underneath are the building blocks of Unicode Technical Standard #39
(Unicode Security Mechanisms): confusable skeletons, script detection,
mixed-script and whole-script confusable checks, a host name comparison and
the one-call check :func:`impersonates`.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from functools import lru_cache

from targa_finding import Confidence, Finding, Kind, Reason, Span

from . import _data
from ._protected import REASON_CODES, Detail, Protected, public_suffix_list_version, registrable_domain

__all__ = [
    "Protected",
    "Detail",
    "REASON_CODES",
    "registrable_domain",
    "PUBLIC_SUFFIX_LIST_VERSION",
    "Finding",
    "Kind",
    "Confidence",
    "Reason",
    "Span",
    "UNICODE_VERSION",
    "skeleton",
    "is_confusable",
    "scripts",
    "mixed_script",
    "whole_script_confusables",
    "is_lookalike_domain",
    "skeleton_distance",
    "impersonates",
    "Match",
    "DEFAULT_AFFIXES",
]

__version__ = "0.3.0"

UNICODE_VERSION: str = _data.unicode_version()
"""Unicode version of the vendored data files."""


def __getattr__(name: str) -> str:
    # PUBLIC_SUFFIX_LIST_VERSION: the VERSION line of the bundled Public
    # Suffix List, read when first asked for.
    if name == "PUBLIC_SUFFIX_LIST_VERSION":
        return public_suffix_list_version()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

# Characters in these scripts are shared by many writing systems and never
# decide which script a string is written in.
_NEUTRAL = frozenset({"Common", "Inherited"})

# UTS #39 section 5.1: Han, Hiragana, Katakana, Hangul and Bopomofo are
# written together in Chinese, Japanese and Korean, so they are augmented with
# the writing systems that combine them.
_AUGMENT = {
    "Han": ("Han_with_Bopomofo", "Japanese", "Korean"),
    "Hiragana": ("Japanese",),
    "Katakana": ("Japanese",),
    "Hangul": ("Korean",),
    "Bopomofo": ("Han_with_Bopomofo",),
}


def skeleton(s: str) -> str:
    """The UTS #39 skeleton of ``s``.

    Two strings that look alike share a skeleton. The steps follow the
    standard: NFD, drop default-ignorable characters (zero-width spaces and
    the like), replace each character with its confusable prototype, NFD again.
    The result is meant for comparison only, never for display.
    """
    table = _data.confusables()
    out = []
    for ch in unicodedata.normalize("NFD", s):
        if _data.is_default_ignorable(ord(ch)):
            continue
        out.append(table.get(ch, ch))
    return unicodedata.normalize("NFD", "".join(out))


def is_confusable(a: str, b: str, *, ignore_case: bool = False) -> bool:
    """True when ``a`` and ``b`` have the same skeleton, so they can pass for each other.

    Following UTS #39, identical strings count as confusable; check ``a != b``
    yourself when you are looking for an imitation. With ``ignore_case=True``
    both strings are case-folded first, so "PAVEL" also matches "pavel".
    """
    if ignore_case:
        a, b = a.casefold(), b.casefold()
    return skeleton(a) == skeleton(b)


def scripts(s: str) -> set[str]:
    """Scripts used in ``s``, by Unicode long name ("Latin", "Cyrillic", ...).

    Characters shared across scripts (digits, punctuation, spaces, combining
    marks) are left out, as are unassigned code points.
    """
    found = set()
    for ch in s:
        sc = _data.script_of(ord(ch))
        if sc not in _NEUTRAL and sc != "Unknown":
            found.add(sc)
    return found


def _augmented(ch: str) -> frozenset[str] | None:
    """Augmented script set of one character, or None when it fits any script."""
    ext = _data.script_extensions(ord(ch))
    if ext & _NEUTRAL or ext == {"Unknown"}:
        return None
    out = set(ext)
    for sc in ext:
        out.update(_AUGMENT.get(sc, ()))
    return frozenset(out)


def mixed_script(s: str) -> bool:
    """True when ``s`` mixes scripts that are not normally written together.

    Uses the UTS #39 resolved script set: "Pаvel" with a Cyrillic "а" is mixed,
    while Japanese text that combines Han, Hiragana and Katakana is not.
    Digits and punctuation never make a string mixed. Note that a string mixing
    whole words from two scripts ("Telegram Телеграм") is mixed too; split on
    spaces first if you want to check word by word.
    """
    resolved: set[str] | None = None
    for ch in s:
        aug = _augmented(ch)
        if aug is None:
            continue
        resolved = set(aug) if resolved is None else resolved & aug
        if not resolved:
            return True
    return False


@lru_cache(maxsize=None)
def _lookalike_scripts() -> dict[str, frozenset[str]]:
    """Prototype string -> scripts that have a character (or the prototype itself) drawn that way."""
    groups: dict[str, set[str]] = {}

    def add(proto: str, text: str) -> None:
        sc = scripts(text)
        if len(sc) == 1:
            groups.setdefault(proto, set()).update(sc)

    for src, proto in _data.confusables().items():
        add(proto, src)
        add(proto, proto)
    return {k: frozenset(v) for k, v in groups.items()}


def whole_script_confusables(s: str) -> set[str]:
    """Other scripts in which every letter of ``s`` has a look-alike.

    "аре" written in Cyrillic returns {"Latin"}: the whole word can be faked
    with Cyrillic letters only, so a mixed-script check alone would not catch
    it. Returns an empty set when no other script can imitate the whole
    string, or when ``s`` has no letters. This is a per-character
    approximation of the UTS #39 whole-script test; it does not prove that
    any particular word in the other script exists.
    """
    groups = _lookalike_scripts()
    own = scripts(s)
    candidates: set[str] | None = None
    for ch in unicodedata.normalize("NFD", s):
        if _data.is_default_ignorable(ord(ch)):
            continue
        sc = _data.script_of(ord(ch))
        if sc in _NEUTRAL or sc == "Unknown":
            continue
        proto = _data.confusables().get(ch, ch)
        here = set(groups.get(proto, ())) | {sc}
        candidates = here if candidates is None else candidates & here
        if not candidates:
            return set()
    return (candidates or set()) - own


# Label separators that host parsing (UTS #46) reads as ".".
_DOTS = str.maketrans("\u3002\uff0e\uff61", "...")


def _host(domain: str, fold: bool = True) -> str:
    host = domain.strip().translate(_DOTS).rstrip(".")
    if fold:
        host = host.casefold()
    labels = []
    for label in host.split("."):
        if label[:4].lower() == "xn--":
            try:
                label = label[4:].encode("ascii").decode("punycode")
            except (UnicodeError, ValueError):
                pass
        labels.append(label)
    return ".".join(labels)


def is_lookalike_domain(a: str, b: str) -> bool:
    """True when two different domain names look the same.

    A trailing dot is dropped, ideographic and fullwidth dots ("。") read as
    ".", and punycode labels ("xn--...") are decoded before skeletons are
    compared, so "telegrarn.org" matches "telegram.org" and
    "xn--pypal-4ve.com" matches "paypal.com". Each host is compared both
    lower-cased and as written (its skeleton lower-cased after), so
    "paypaI.com" with a capital i matches "paypal.com". The same domain
    written twice, in any case, returns False. Pass bare host names, not URLs.
    """
    if _host(a) == _host(b):
        return False
    return not _domain_keys(a).isdisjoint(_domain_keys(b))


def _domain_keys(domain: str) -> set[str]:
    # "I" and "l" are confusable only before lower-casing ("i" is not "l").
    # The as-written key takes the skeleton again after lower-casing, so an
    # upper-case letter whose lower-case form has a mapping ("M" -> "m" ->
    # "rn") still gets it: "TEIEGRAM.ORG" matches "telegram.org".
    return {skeleton(_host(domain)), skeleton(skeleton(_host(domain, fold=False)).casefold())}


def skeleton_distance(a: str, b: str) -> int:
    """Edit distance between the skeletons of ``a`` and ``b``.

    Counts insertions, deletions, substitutions and swaps of two adjacent
    characters (optimal string alignment distance). 0 means confusable; small
    numbers catch typo look-alikes such as "telgram". Where to draw the line
    is up to you.
    """
    return _osa(skeleton(a), skeleton(b))


def _osa(x: str, y: str) -> int:
    prev2: list[int] = []
    prev = list(range(len(y) + 1))
    for i in range(1, len(x) + 1):
        cur = [i] + [0] * len(y)
        for j in range(1, len(y) + 1):
            cost = 0 if x[i - 1] == y[j - 1] else 1
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost)
            if i > 1 and j > 1 and x[i - 1] == y[j - 2] and x[i - 2] == y[j - 1]:
                cur[j] = min(cur[j], prev2[j - 2] + 1)
        prev2, prev = prev, cur
    return prev[len(y)]


DEFAULT_AFFIXES: frozenset[str] = frozenset(
    {
        "support", "official", "admin", "administrator", "help", "helpdesk",
        "helper", "team", "real", "the", "mod", "moderator", "service",
        "care", "desk", "staff", "agent", "manager", "ceo", "owner", "founder",
        "customer", "customercare", "assistance", "assist", "verify",
        "verified", "security", "recovery", "claim", "airdrop", "bot",
    }
)
"""Words imitators add around a name: "binance_support", "official_binance"."""


@dataclass(frozen=True)
class Match:
    """What :func:`impersonates` found.

    ``protected`` is the name being copied, exactly as you passed it. ``kind``
    says how: "identical", "confusable", "separator", "affix" or "typo".
    """

    protected: str
    kind: str


def _plain(s: str) -> str:
    return s.strip().lstrip("@").casefold()


def _fold(s: str) -> str:
    """Comparison key: case-folded skeleton, so "0"/"O"/"o" fall together.

    One step past UTS #39: "l" is folded into "i", because a digit one, a
    lowercase L and a capital i stand in for each other in handles ("b1nance").
    """
    return skeleton(s.casefold()).casefold().replace("l", "i")


def _squash(s: str) -> str:
    """``s`` without separators (underscores, dots, spaces, dashes, emoji...)."""
    return "".join(ch for ch in s if ch.isalnum())


class _Cores:
    """``key`` and everything left of it after taking affixes off either end.

    Each such core is ``key[i:j]``, where ``key[:i]`` and ``key[j:]`` are runs
    of affixes and ``i < j``. Only those positions are kept: listing every core
    would take time cubic in the length of ``key``.
    """

    def __init__(self, key: str, affix_keys: tuple[str, ...]) -> None:
        self.key = key
        n = len(key)
        starts, todo = {0}, [0]
        while todo:
            i = todo.pop()
            for a in affix_keys:
                k = i + len(a)
                if k < n and k not in starts and key.startswith(a, i):
                    starts.add(k)
                    todo.append(k)
        ends, todo = {n}, [n]
        while todo:
            j = todo.pop()
            for a in affix_keys:
                k = j - len(a)
                if k > 0 and k not in ends and key.endswith(a, 0, j):
                    ends.add(k)
                    todo.append(k)
        self.starts = sorted(starts) if n else []
        self.ends = ends

    def __contains__(self, core: str) -> bool:
        size = len(core)
        return any(i + size in self.ends and self.key.startswith(core, i) for i in self.starts)

    def near(self, word: str, max_distance: int) -> bool:
        """A core 1 to ``max_distance`` edits from ``word``; only cores whose
        length is within ``max_distance`` of it can be."""
        size = len(word)
        for i in self.starts:
            for j in range(max(i + 1, i + size - max_distance), i + size + max_distance + 1):
                if j in self.ends and 0 < _osa(self.key[i:j], word) <= max_distance:
                    return True
        return False


def impersonates(
    name: str,
    protected: Iterable[str],
    *,
    identical: bool = False,
    max_distance: int = 0,
    affixes: Iterable[str] | None = None,
) -> Match | None:
    """Does ``name`` pass for one of the ``protected`` names?

    For Telegram-style handles and display names: pass the name of a new
    member (or of whoever just messaged) and the names you protect, such as
    your admins or your brand. Returns a :class:`Match`, or ``None``.

    Checked in this order, for each protected name:

    - "identical": the same name, ignoring case and a leading "@". Only
      reported with ``identical=True``; use it for display names, where you
      already know the account is a different one.
    - "confusable": look-alike characters ("Pаvel" with a Cyrillic "а",
      "b1nance", "telegrarn").
    - "separator": the same name with separators added or removed
      ("bin_ance", "b.i.n.a.n.c.e").
    - "affix": the name with digits or words such as "support", "official"
      or "admin" around it ("binance_support", "real_binance_24"). Pass your
      own ``affixes`` to replace :data:`DEFAULT_AFFIXES`.
    - "typo": within ``max_distance`` edits after all of the above
      ("binnance"). Off by default; only names of five characters or more
      are compared, because short names collide with ordinary words.

    The function compares strings. It does not know who really owns a name:
    compare account ids yourself before acting on a match.
    """
    cand = _plain(name)
    if not cand:
        return None
    affix_keys = tuple(
        {_fold(a) for a in (DEFAULT_AFFIXES if affixes is None else affixes) if a}
    )
    cand_fold = _fold(cand)
    squashed = _squash(cand)
    cand_sq = _fold(squashed)
    cores = [_Cores(_fold(v), affix_keys) for v in dict.fromkeys((squashed, squashed.strip("0123456789")))]
    typo: Match | None = None
    for original in protected:
        prot = _plain(original)
        if not prot:
            continue
        if cand == prot:
            if identical:
                return Match(original, "identical")
            continue
        if cand_fold == _fold(prot):
            return Match(original, "confusable")
        prot_sq = _fold(_squash(prot))
        if not prot_sq:
            continue
        if cand_sq == prot_sq:
            return Match(original, "separator")
        if any(prot_sq in c for c in cores):
            return Match(original, "affix")
        if typo is None and max_distance > 0 and len(prot_sq) >= 5:
            if any(c.near(prot_sq, max_distance) for c in cores):
                typo = Match(original, "typo")
    return typo
