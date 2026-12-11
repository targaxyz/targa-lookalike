"""What exactly a candidate changed to copy a protected entry: the facts
behind the reasons of a finding."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

from . import _data
from ._data import casefold, nfd
from ._engine import DIGIT, Affixes, Hit, HitKind, Index, Keyed, is_letter
from ._host import is_white_space


class SwapClass(Enum):
    CONFUSABLE = "confusable"
    ASCII_ONE = "ascii_one"
    ASCII_PAIR = "ascii_pair"
    DIGIT = "digit"
    ACCENT = "accent"
    VARIANT = "variant"


@dataclass(frozen=True)
class Swap:
    cand: str
    prot: str
    cls: SwapClass
    #: For ASCII_PAIR: the fewest letters an entry needs for the pair to count.
    min_letters: int = 0


@dataclass(frozen=True)
class Seps:
    #: "added", "removed" or "changed".
    how: str
    #: For "added": the separators added.
    added: tuple[str, ...] = ()
    #: For "added": how many; for "changed": how many more than the entry.
    count: int = 0


@dataclass(frozen=True)
class Typo:
    #: "swapped", "doubled", "undoubled", "dropped", "added", "replaced" or "two".
    how: str
    a: str = ""
    b: str = ""


@dataclass
class Facts:
    swaps: list[Swap] = field(default_factory=list)
    invisible: list[str] = field(default_factory=list)
    seps: Seps | None = None
    edge: list[str] = field(default_factory=list)
    words: list[str] = field(default_factory=list)
    glued: bool = False
    digits: str = ""
    edit: Typo | None = None
    scripts: list[str] = field(default_factory=list)

    def only_separators(self) -> bool:
        return not self.swaps and not self.invisible and not self.words and not self.digits and self.edit is None


#: Scripts whose letters join, where zero-width joiners are ordinary spelling.
JOINING = frozenset(
    {
        "Arabic", "Syriac", "Nko", "Mongolian", "Devanagari", "Bengali", "Gurmukhi",
        "Gujarati", "Oriya", "Tamil", "Telugu", "Kannada", "Malayalam", "Sinhala",
        "Khmer", "Myanmar", "Tibetan", "Thai", "Lao",
    }
)  # fmt: skip


def _is_variation_selector(ch: str) -> bool:
    cp = ord(ch)
    return 0xFE00 <= cp <= 0xFE0F or 0xE0100 <= cp <= 0xE01EF or 0x180B <= cp <= 0x180D or cp == 0x180F


def is_mark(ch: str) -> bool:
    """An accent, a tone mark or another mark that is not part of the key."""
    return (
        not ch.isascii() and not is_letter(ch) and (_data.combining_class(ch) != 0 or _data.is_mark(ch))
    )


_INVISIBLE, _SEPARATOR, _NOTHING = 0, 1, 2


def _other(chars: str, at: int) -> int:
    ch = chars[at]
    if not _data.is_default_ignorable(ord(ch)):
        return _SEPARATOR
    if _is_variation_selector(ch):
        return _NOTHING
    if ch in "‌‍":
        before = None
        for c in reversed(chars[:at]):
            if not is_mark(c):
                before = c
                break
        if before is None:
            joins = False
        elif is_letter(before):
            joins = _data.deciding_script(before) in JOINING
        else:
            joins = True
        if joins:
            return _NOTHING
    return _INVISIBLE


def _base(s: str) -> str:
    return casefold("".join(c for c in nfd(s) if not is_mark(c)))


_VARIANTS = ("iı", "يیىې", "كکڪ", "هھہەة")


def _variant(cand: str, prot: str) -> bool:
    if len(cand) != 1 or len(prot) != 1:
        return False
    return any(cand in s and prot in s for s in _VARIANTS)


def classify(cand: str, prot: str) -> Swap | None:
    if casefold(cand) == casefold(prot):
        return None
    if _base(cand) == _base(prot):
        return Swap(cand, prot, SwapClass.ACCENT)
    if _variant(cand, prot):
        return Swap(cand, prot, SwapClass.VARIANT)
    if not (cand.isascii() and prot.isascii()):
        return Swap(cand, prot, SwapClass.CONFUSABLE)

    def digit(s: str) -> bool:
        return any("0" <= c <= "9" for c in s)

    if digit(cand) != digit(prot):
        return Swap(cand, prot, SwapClass.DIGIT)
    if len(cand) == 1 and len(prot) == 1:
        return Swap(cand, prot, SwapClass.ASCII_ONE)

    def d(s: str) -> bool:
        return s.lower() in ("d", "cl")

    return Swap(cand, prot, SwapClass.ASCII_PAIR, 8 if d(cand) or d(prot) else 7)


def _letters(chars: str, start: int, to: int) -> str:
    out = []
    for at in range(start, len(chars)):
        ch = chars[at]
        accent = is_mark(ch) and not _data.is_default_ignorable(ord(ch))
        if at > to and not accent:
            break
        if is_letter(ch) or accent:
            out.append(ch)
    return "".join(out)


def _run_end(k: Keyed, at: int, limit: int) -> int:
    end = at + 1
    while end < limit and k.src[end] == k.src[at]:
        end += 1
    return end


def _separators(chars: str, k: Keyed, start: int, end: int) -> list[tuple[int, str]]:
    out: list[tuple[int, str]] = []
    pos = start
    first = k.src[start]
    last = k.last[end - 1]
    for at in range(first + 1, last):
        ch = chars[at]
        if is_letter(ch) or is_mark(ch) or _other(chars, at) != _SEPARATOR:
            continue
        while pos < end and k.src[pos] < at:
            pos += 1
        if is_white_space(ch):
            ch = " "
        if not out or out[-1][0] != pos - start:
            out.append((pos - start, ch))
    return out


def _edges(chars: str, first: int, last: int) -> list[str]:
    out: list[str] = []
    positions = list(range(0, first)) + list(range(last + 1, len(chars)))
    for at in positions:
        ch = chars[at]
        visible = not is_letter(ch) and not is_mark(ch) and not is_white_space(ch) and _other(chars, at) == _SEPARATOR
        if visible and ch not in out:
            out.append(ch)
    return out


def _edit(x: str, y: str) -> tuple:
    p = 0
    while p < len(x) and p < len(y) and x[p] == y[p]:
        p += 1

    def doubled(s: str, q: int) -> bool:
        return (q > 0 and s[q - 1] == s[q]) or (q + 1 < len(s) and s[q + 1] == s[q])

    if len(x) == len(y) and p < len(x):
        if p + 1 < len(x) and x[p] == y[p + 1] and x[p + 1] == y[p] and x[p + 2 :] == y[p + 2 :]:
            return ("swapped", p, p + 1)
        if x[p + 1 :] == y[p + 1 :]:
            return ("replaced", p, p)
    elif len(x) == len(y) + 1 and x[p + 1 :] == y[p:]:
        return ("doubled", p) if doubled(x, p) else ("added", p)
    elif len(x) + 1 == len(y) and x[p:] == y[p + 1 :]:
        return ("undoubled", p) if doubled(y, p) else ("dropped", p)
    return ("two",)


def explain(index: Index, hit: Hit, chars: str, affixes: Affixes) -> Facts:
    """Works out what the candidate ``chars`` changed to match the hit's entry."""
    from . import mixed_script, scripts

    facts = Facts()
    item = index.item(hit.item)
    prot = index.key_of(hit.item, hit.reading)
    cand = hit.cand
    if hit.start >= hit.end or hit.end > len(cand.key) or not prot.key:
        return facts
    first = cand.src[hit.start]
    last = cand.last[hit.end - 1]
    m = len(prot.key)

    if hit.kind is HitKind.TYPO:

        def small(c: str) -> str:
            low = c.lower()
            return low[0] if low else c

        def ours(k: int) -> str:
            i = hit.start + k
            at = cand.src[i] if i < len(cand.src) else 0
            return small(chars[at] if at < len(chars) else " ")

        def theirs(k: int) -> str:
            at = prot.src[k] if k < len(prot.src) else 0
            return small(item.text[at] if at < len(item.text) else " ")

        found = _edit(cand.key[hit.start : hit.end], prot.key) if hit.distance == 1 else ("two",)
        how = found[0]
        if how == "swapped":
            facts.edit = Typo("swapped", theirs(found[1]), theirs(found[2]))
        elif how in ("doubled", "added"):
            facts.edit = Typo(how, ours(found[1]))
        elif how in ("undoubled", "dropped"):
            facts.edit = Typo(how, theirs(found[1]))
        elif how == "replaced":
            facts.edit = Typo("replaced", theirs(found[1]), ours(found[2]))
        else:
            facts.edit = Typo("two")
    else:
        i, j = hit.start, 0
        while i < hit.end and j < m:
            ie = _run_end(cand, i, hit.end)
            je = _run_end(prot, j, m)
            while ie - i != je - j:
                if ie - i < je - j and ie < hit.end:
                    ie = _run_end(cand, ie, hit.end)
                elif ie - i > je - j and je < m:
                    je = _run_end(prot, je, m)
                else:
                    break
            c = _letters(chars, cand.src[i], cand.last[ie - 1])
            p = _letters(item.text, prot.src[j], prot.last[je - 1])
            swap = classify(c, p)
            if swap is not None and swap not in facts.swaps:
                facts.swaps.append(swap)
            i, j = ie, je
        mine = _separators(chars, cand, hit.start, hit.end)
        theirs_seps = _separators(item.text, prot, 0, m)
        if mine != theirs_seps:
            if not theirs_seps:
                added: list[str] = []
                for _, ch in mine:
                    if ch not in added:
                        added.append(ch)
                facts.seps = Seps("added", tuple(added), len(mine))
            elif not mine:
                facts.seps = Seps("removed")
            else:
                facts.seps = Seps("changed", count=max(0, len(mine) - len(theirs_seps)))

    for at in range(first + 1, last):
        ch = chars[at]
        if _other(chars, at) == _INVISIBLE and ch not in facts.invisible:
            facts.invisible.append(ch)

    def gap(a: int, b: int) -> bool:
        return any(not is_letter(ch) and not is_mark(ch) for ch in chars[a:b])

    if hit.before and hit.before[-1][0] != DIGIT:
        facts.glued = facts.glued or not gap(cand.src[hit.start - 1], first)
    if hit.after and hit.after[0][0] != DIGIT:
        facts.glued = facts.glued or not gap(last, cand.src[hit.after[0][1]])
    for step, frm, _ in hit.before + hit.after:
        if step == DIGIT:
            at = cand.src[frm]
            if at < len(chars):
                facts.digits += chars[at]
        elif step < len(affixes.words):
            word = affixes.words[step]
            if word not in facts.words:
                facts.words.append(word)

    if not hit.before and not hit.after:
        mine_edges = _edges(chars, first, last)
        pf, pl = prot.src[0], prot.last[m - 1]
        if mine_edges and mine_edges != _edges(item.text, pf, pl):
            facts.edge = mine_edges

    core = chars[first : last + 1]
    if mixed_script(core) and not mixed_script(item.text):
        facts.scripts = sorted(scripts(core))
    return facts


def hidden(chars: str) -> list[str]:
    """Any character hidden anywhere in ``chars``."""
    out: list[str] = []
    for at, ch in enumerate(chars):
        if _data.is_default_ignorable(ord(ch)) and _other(chars, at) == _INVISIBLE and ch not in out:
            out.append(ch)
    return out


def describe(group: str) -> str:
    """How a character or a short group is named in a reason."""
    if len(group) != 1:
        return f"“{group}”"
    ch = group
    if "0" <= ch <= "9":
        return f"digit {ch}"
    script = _data.deciding_script(ch)
    if script is not None and ch.isascii():
        return f"{script} {ch}"
    if script is not None:
        return f"{script} {ch} (U+{ord(ch):04X})"
    return f"{ch} (U+{ord(ch):04X})"
