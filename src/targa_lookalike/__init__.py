"""Detect look-alike names and domains with public Unicode data.

Built on Unicode Technical Standard #39 (Unicode Security Mechanisms):
confusable skeletons, script detection, mixed-script and whole-script
confusable checks.
"""

from __future__ import annotations

import unicodedata
from functools import lru_cache

from . import _data

__all__ = [
    "UNICODE_VERSION",
    "skeleton",
    "is_confusable",
    "scripts",
    "mixed_script",
    "whole_script_confusables",
    "is_lookalike_domain",
    "skeleton_distance",
]

__version__ = "0.1.0"

UNICODE_VERSION: str = _data.unicode_version()
"""Unicode version of the vendored data files."""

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


def _host(domain: str) -> str:
    host = domain.strip().rstrip(".").casefold()
    labels = []
    for label in host.split("."):
        if label.startswith("xn--"):
            try:
                label = label[4:].encode("ascii").decode("punycode")
            except (UnicodeError, ValueError):
                pass
        labels.append(label)
    return ".".join(labels)


def is_lookalike_domain(a: str, b: str) -> bool:
    """True when two different domain names look the same.

    Both hosts are lower-cased, a trailing dot is dropped and punycode labels
    ("xn--...") are decoded before their skeletons are compared, so
    "telegrarn.org" matches "telegram.org" and "xn--pypal-4ve.com" matches
    "paypal.com". The same domain written twice returns False. Pass bare host
    names, not URLs.
    """
    ha, hb = _host(a), _host(b)
    return ha != hb and skeleton(ha) == skeleton(hb)


def skeleton_distance(a: str, b: str) -> int:
    """Edit distance between the skeletons of ``a`` and ``b``.

    Counts insertions, deletions, substitutions and swaps of two adjacent
    characters (optimal string alignment distance). 0 means confusable; small
    numbers catch typo look-alikes such as "telgram". Where to draw the line
    is up to you.
    """
    x, y = skeleton(a), skeleton(b)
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
