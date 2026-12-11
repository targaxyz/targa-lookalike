"""The matcher behind ``Protected``: comparison keys, the index of protected
entries, and the search for the entry a candidate copies.

Every protected entry is stored under two comparison keys. A candidate is
turned into the same kind of keys and looked up, so finding an exact,
look-alike or separator match costs the same whatever the length of the
list. Words and digits around a name are taken off the candidate, not tried
per entry, and typos are found through an index of the keys with one or two
letters deleted.

A key is a ``str``: every key character is one code point.
"""

from __future__ import annotations

import unicodedata
from array import array
from bisect import bisect_left
from dataclasses import dataclass, field
from enum import Enum, IntEnum
from typing import Callable, Iterable

from . import _data
from ._data import casefold

#: Longest candidate and longest protected entry, in characters.
MAX_CHARS = 128
#: Longest comparison key.
MAX_KEY = 512
#: Typos are searched for keys of at most this many characters.
TYPO_MAX_KEY = 64
#: At most this many entries are compared letter by letter per typo lookup.
TYPO_MAX_VERIFY = 64
#: At most this many "name with words taken off" forms get a typo lookup.
TYPO_MAX_CORES = 8


class Reading(IntEnum):
    FOLDED = 0
    VISUAL = 1
    CAPITALS = 2
    SHOUTED = 3


def slot(reading: Reading) -> int:
    return 1 if reading is Reading.VISUAL else 0


@dataclass
class Keyed:
    key: str = ""
    src: list[int] = field(default_factory=list)
    last: list[int] = field(default_factory=list)
    digit: list[bool] = field(default_factory=list)
    letters: int = 0


def is_numeric(ch: str) -> bool:
    """Rust's char::is_numeric: General_Category Nd, Nl or No."""
    if ch.isascii():
        return "0" <= ch <= "9"
    return unicodedata.category(ch)[0] == "N"


def _folded(ch: str) -> str:
    if ch.isascii():
        return ch.lower()
    return _data.case_folding().get(ch, ch)


def _prototype(ch: str) -> str:
    return _data.confusables().get(ch, ch)


def _bases(ch: str) -> str:
    """Canonical decomposition of one character without its marks."""
    if ch.isascii():
        return ch
    return "".join(
        p for p in _data.nfd(ch) if _data.combining_class(p) == 0 and not _data.is_default_ignorable(ord(p))
    )


_LEET = {"3": "e", "4": "a", "5": "s", "7": "t", "8": "b"}


def _leet(ch: str, one_as_i: bool) -> str:
    if ch == "1" and one_as_i:
        return "i"
    return _LEET.get(ch, ch)


_LETTER_CACHE: dict[str, bool] = {}


def is_letter(ch: str) -> bool:
    """What a key is made of: letters and digits; characters of a script that
    are drawn like one; marks that spell a word in their script."""
    if ch.isascii():
        return ch.isalnum()
    known = _LETTER_CACHE.get(ch)
    if known is not None:
        return known
    if _data.is_alnum(ch):
        result = True
    elif _data.deciding_script(ch) is None:
        result = False
    elif _data.is_mark(ch):
        result = _data.combining_class(ch) == 0
    else:
        proto = _data.confusables().get(ch)
        result = proto is not None and any(_data.is_alnum(p) for p in proto)
    if len(_LETTER_CACHE) < 100_000:
        _LETTER_CACHE[ch] = result
    return result


def _visual(ch: str, one_as_i: bool, keep_capital_l: bool, out: list[str]) -> None:
    for q in _prototype(_leet(ch, one_as_i)):
        if q == "L" and keep_capital_l:
            out.append("L")
            continue
        for x in _folded(q):
            for y in _prototype(x):
                for z in _bases(y):
                    for c in _folded(z):
                        if is_letter(c):
                            out.append(c)


_PAIRS = {("r", "n"): "m", ("v", "v"): "w", ("c", "l"): "d"}


_PIECES: dict[tuple[str, Reading, bool], tuple[str, bool]] = {}


def _letter_piece(ch: str, reading: Reading, one_as_i: bool) -> tuple[str, bool]:
    """The key characters of one character under ``reading`` (empty when it
    is not a letter), and whether it is a digit. Remembered."""
    result = (_piece(ch, reading, one_as_i), is_numeric(ch)) if is_letter(ch) else ("", False)
    if len(_PIECES) < 200_000:
        _PIECES[(ch, reading, one_as_i)] = result
    return result


def _piece(ch: str, reading: Reading, one_as_i: bool) -> str:
    """The key characters of one letter under ``reading``."""
    piece: list[str] = []
    for b in _bases(ch):
        if reading is Reading.FOLDED:
            for f in _folded(b):
                _visual(f, one_as_i, False, piece)
        elif reading is Reading.VISUAL:
            if b == "L":
                piece.append("L")
            else:
                _visual(b, one_as_i, True, piece)
        elif b == "I":
            piece.append("i")
        elif b == "L":
            piece.append("l")
        elif reading is Reading.SHOUTED and b == "l":
            piece.append("i")
        else:
            _visual(b, one_as_i, False, piece)
    return "".join(piece)


def keyed(chars: str, reading: Reading, one_as_i: bool) -> Keyed:
    """The comparison key of ``chars``: separators, marks and invisible
    characters dropped, every letter replaced by what it is drawn like."""
    key: list[str] = []
    src: list[int] = []
    last: list[int] = []
    digit: list[bool] = []
    letters = 0
    pieces = _PIECES
    for index, ch in enumerate(chars[:65535]):
        memo = pieces.get((ch, reading, one_as_i))
        if memo is None:
            memo = _letter_piece(ch, reading, one_as_i)
        piece, numeric = memo
        if not piece:
            continue
        if len(key) + len(piece) > MAX_KEY:
            break
        letters += 1
        for c in piece:
            joined = _PAIRS.get((key[-1], c)) if key else None
            if joined is not None:
                key[-1] = joined
                last[-1] = index
            else:
                key.append(c)
                src.append(index)
                last.append(index)
                digit.append(numeric)
    return Keyed("".join(key), src, last, digit, letters)


@dataclass
class Item:
    text: str
    entry: int
    weak: bool
    letters: int
    keys: tuple[str, str]


class HitKind(Enum):
    IDENTICAL = 0
    EXACT = 1
    AFFIX = 2
    TYPO = 3


#: A step of a run of affixes: the index of the word used, or DIGIT.
DIGIT = -1


@dataclass
class Hit:
    item: int
    kind: HitKind
    reading: Reading
    cand: Keyed
    start: int
    end: int
    before: list[tuple[int, int, int]] = field(default_factory=list)
    after: list[tuple[int, int, int]] = field(default_factory=list)
    distance: int = 0


class Affixes:
    """Affix words as compared, with the word as given for messages."""

    def __init__(self, words: Iterable[str] = ()) -> None:
        self.keys: list[str] = []
        self.words: list[str] = []
        for word in words:
            chars = casefold(word)[:MAX_CHARS]
            key = keyed(chars, Reading.FOLDED, False).key
            if key and key not in self.keys:
                self.keys.append(key)
                self.words.append(chars)


class _Cores:
    """Where a "name with affixes taken off" may start and end in a key."""

    def __init__(self, cand: Keyed, affixes: Affixes) -> None:
        key = cand.key
        n = len(key)
        starts: list[tuple[int, int] | None] = [None] * (n + 1)
        ends: list[tuple[int, int] | None] = [None] * (n + 1)
        starts[0] = (0, DIGIT)
        ends[n] = (n, DIGIT)
        todo = [0]
        while todo:
            i = todo.pop()
            reached: list[tuple[int, int]] = []
            if cand.digit[i]:
                k = i + 1
                while k < n and cand.src[k] == cand.src[i]:
                    k += 1
                reached.append((k, DIGIT))
            for wid, a in enumerate(affixes.keys):
                if key.startswith(a, i):
                    reached.append((i + len(a), wid))
            for k, step in reached:
                if k < n and starts[k] is None:
                    starts[k] = (i, step)
                    todo.append(k)
        todo = [n]
        while todo:
            j = todo.pop()
            reached = []
            if cand.digit[j - 1]:
                k = j - 1
                while k > 0 and cand.src[k - 1] == cand.src[j - 1]:
                    k -= 1
                reached.append((k, DIGIT))
            for wid, a in enumerate(affixes.keys):
                if len(a) < j and key.endswith(a, 0, j):
                    reached.append((j - len(a), wid))
            for k, step in reached:
                if k > 0 and ends[k] is None:
                    ends[k] = (j, step)
                    todo.append(k)
        self.starts = starts
        self.ends = ends

    def pairs(self) -> Iterable[tuple[int, int]]:
        n = len(self.starts) - 1
        ends = [j for j in range(1, n + 1) if self.ends[j] is not None]
        for i in range(n):
            if self.starts[i] is None:
                continue
            for j in ends:
                if j > i and (i, j) != (0, n):
                    yield i, j

    def steps(self, start: int, end: int) -> tuple[list[tuple[int, int, int]], list[tuple[int, int, int]]]:
        before = []
        k = start
        while k > 0:
            got = self.starts[k]
            if got is None:
                break
            frm, step = got
            before.append((step, frm, k))
            k = frm
        before.reverse()
        after = []
        n = len(self.ends) - 1
        j = end
        while j < n:
            got = self.ends[j]
            if got is None:
                break
            to, step = got
            after.append((step, j, to))
            j = to
        return before, after


def _neighbourhood(key: str, deletions: int) -> list[str]:
    """``key`` with up to ``deletions`` characters left out."""
    out = [key]
    if deletions == 0:
        return out
    n = len(key)
    for i in range(n):
        out.append(key[:i] + key[i + 1 :])
        if deletions >= 2:
            for j in range(i + 1, n):
                out.append(key[:i] + key[i + 1 : j] + key[j + 1 :])
    return out


def allowed_edits(letters: int, weak: bool, maximum: int) -> int:
    """Edits allowed for an entry of ``letters`` letters."""
    if weak:
        return 0
    by_length = 0 if letters <= 4 else 1 if letters <= 9 else 2
    return min(by_length, maximum)


def prefix_distance(x: str, y: str, limit: int) -> int:
    """Optimal string alignment distance between ``x`` and ``y``, or
    ``limit + 1`` when it is larger. Only a band of ``2 * limit + 1`` cells
    per row is filled in."""
    m = len(y)
    limit = min(limit, max(len(x), m))
    over = limit + 1
    prev2 = [over] * (m + 1)
    prev = [over] * (m + 1)
    cur = [over] * (m + 1)
    for j in range(min(limit, m) + 1):
        prev[j] = j
    result = prev[m]
    for i in range(1, len(x) + 1):
        lo = max(0, i - limit)
        hi = min(m, i + limit)
        if lo > hi:
            result = over
            continue
        if lo == 0:
            cur[0] = i
        else:
            cur[lo - 1] = over
        xi = x[i - 1]
        for j in range(max(lo, 1), hi + 1):
            cost = 0 if xi == y[j - 1] else 1
            best = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost)
            if i > 1 and j > 1 and xi == y[j - 2] and x[i - 2] == y[j - 1]:
                best = min(best, prev2[j - 2] + 1)
            cur[j] = min(best, over)
        result = cur[m] if hi == m else over
        prev2, prev, cur = prev, cur, prev2
    return result


class Index:
    """The index of protected entries."""

    def __init__(self) -> None:
        self.items: list[Item] = []
        self.plain: dict[str, int] = {}
        self.keys: tuple[dict[str, list[int]], dict[str, list[int]]] = ({}, {})
        self.lens: set[int] = set()
        # Sorted (hash of a key with letters deleted) << id_bits | item.
        self.typo: array[int] = array("Q")
        self.id_bits = 20
        self.typo_distance = 0
        self.typo_built: int | None = None

    def copy(self) -> Index:
        other = Index()
        other.items = self.items
        other.plain = self.plain
        other.keys = self.keys
        other.lens = self.lens
        other.typo = self.typo
        other.id_bits = self.id_bits
        other.typo_distance = self.typo_distance
        other.typo_built = self.typo_built
        return other

    def add(self, text: str, entry: int, weak: Callable[[str, int], bool]) -> None:
        if not text or len(text) > MAX_CHARS:
            return
        plain = casefold(text)
        if plain in self.plain:
            return
        folded = keyed(text, Reading.FOLDED, False)
        if not folded.key:
            return
        visual = keyed(text, Reading.VISUAL, False)
        iid = len(self.items)
        for s, key in enumerate((folded.key, visual.key)):
            self.keys[s].setdefault(key, []).append(iid)
            self.lens.add(len(key))
        self.items.append(Item(text, entry, weak(plain, folded.letters), folded.letters, (folded.key, visual.key)))
        self.plain[plain] = iid
        self.typo_built = None

    def _hash(self, s: int, variant: str) -> int:
        h = hash(variant) ^ (s * 0x9E3779B97F4A7C15)
        return h & ((1 << (64 - self.id_bits)) - 1)

    def index_typos(self, maximum: int) -> None:
        if self.typo_built == maximum:
            return
        self.typo_built = maximum
        self.typo_distance = 0
        self.id_bits = max(20, len(self.items).bit_length())
        bits = self.id_bits
        found: array[int] = array("Q")
        for iid, item in enumerate(self.items):
            allowed = allowed_edits(item.letters, item.weak, maximum)
            if allowed == 0:
                continue
            for s, key in enumerate(item.keys):
                if len(key) > TYPO_MAX_KEY or (s == 1 and key == item.keys[0]):
                    continue
                self.typo_distance = max(self.typo_distance, allowed)
                found.extend({self._hash(s, v) << bits | iid for v in _neighbourhood(key, allowed)})
        ordered = sorted(found)
        del found
        self.typo = array("Q", (v for i, v in enumerate(ordered) if i == 0 or v != ordered[i - 1]))

    def item(self, iid: int) -> Item:
        return self.items[iid]

    def identical(self, plain: str) -> int | None:
        return self.plain.get(plain)

    def lookup(self, reading: Reading, key: str) -> int | None:
        ids = self.keys[slot(reading)].get(key)
        return ids[0] if ids else None

    def near(self, reading: Reading, key: str, maximum: int) -> tuple[int, int] | None:
        """The closest entry within its allowed number of edits of ``key``."""
        if len(key) < 4 or len(key) > TYPO_MAX_KEY or self.typo_distance == 0:
            return None
        s = slot(reading)
        seen: list[int] = []
        bits = self.id_bits
        mask = (1 << bits) - 1
        table = self.typo
        for variant in _neighbourhood(key, min(self.typo_distance, maximum)):
            h = self._hash(s, variant)
            at = bisect_left(table, h << bits)
            end = (h + 1) << bits
            while at < len(table) and table[at] < end:
                iid = table[at] & mask
                if len(seen) < TYPO_MAX_VERIFY and iid not in seen:
                    seen.append(iid)
                at += 1
        best: tuple[int, int] | None = None
        for iid in seen:
            item = self.items[iid]
            allowed = allowed_edits(item.letters, item.weak, maximum)
            d = prefix_distance(key, item.keys[s], allowed)
            if 1 <= d <= allowed and (best is None or (d, iid) < (best[1], best[0])):
                best = (iid, d)
        return best

    def search(self, chars: str, affixes: Affixes, typos: int) -> Hit | None:
        """The entry ``chars`` copies, if any."""
        if not self.items:
            return None
        plain = casefold(chars)
        has_one = "1" in chars
        shouted = any("A" <= c <= "Z" for c in chars) and not any(c.islower() and c != "l" for c in chars)
        capitals = Reading.SHOUTED if shouted else Reading.CAPITALS
        readings: list[tuple[Reading, Keyed]] = []
        for reading, one_as_i in (
            (Reading.FOLDED, False),
            (Reading.VISUAL, False),
            (capitals, False),
            (Reading.VISUAL, True),
            (capitals, True),
        ):
            if one_as_i and not has_one:
                continue
            cand = keyed(chars, reading, one_as_i)
            seen = any(slot(r) == slot(reading) and k.key == cand.key for r, k in readings)
            if cand.key and not seen:
                readings.append((reading, cand))
        same = self.identical(plain)
        if same is not None:
            if not readings:
                return None
            reading, cand = readings[0]
            return Hit(same, HitKind.IDENTICAL, reading, cand, 0, len(cand.key))
        for reading, cand in readings:
            found = self.lookup(reading, cand.key)
            if found is not None:
                return Hit(found, HitKind.EXACT, reading, cand, 0, len(cand.key))
        cores = [_Cores(cand, affixes) for _, cand in readings]
        best: tuple[int, int, int, int] | None = None
        for at, (reading, cand) in enumerate(readings):
            for i, j in cores[at].pairs():
                length = j - i
                if length not in self.lens:
                    continue
                if best is not None and best[3] - best[2] > length:
                    continue
                found = self.lookup(reading, cand.key[i:j])
                if found is not None:
                    if best is None or (best[3] - best[2], -best[1]) < (length, -found):
                        best = (at, found, i, j)
        if best is not None:
            at, found, i, j = best
            reading, cand = readings[at]
            hit = Hit(found, HitKind.AFFIX, reading, cand, i, j)
            hit.before, hit.after = cores[at].steps(i, j)
            return hit
        if typos == 0:
            return None
        tbest: tuple[int, int, int, int, int] | None = None
        for at, (reading, cand) in enumerate(readings):
            if reading in (Reading.CAPITALS, Reading.SHOUTED):
                continue
            n = len(cand.key)
            parts = sorted(cores[at].pairs(), key=lambda p: p[1] - p[0])
            for i, j in [(0, n)] + parts[:TYPO_MAX_CORES]:
                near = self.near(reading, cand.key[i:j], typos)
                if near is not None:
                    found, d = near
                    rank = (d, n - (j - i), found)
                    if tbest is None or rank < (tbest[4], n - (tbest[3] - tbest[2]), tbest[1]):
                        tbest = (at, found, i, j, d)
            if tbest is not None:
                break
        if tbest is None:
            return None
        at, found, i, j, d = tbest
        reading, cand = readings[at]
        hit = Hit(found, HitKind.TYPO, reading, cand, i, j, distance=d)
        hit.before, hit.after = cores[at].steps(i, j)
        return hit

    def key_of(self, iid: int, reading: Reading) -> Keyed:
        """The entry's key that a hit under ``reading`` was compared to."""
        r = Reading.VISUAL if reading is Reading.VISUAL else Reading.FOLDED
        return keyed(self.items[iid].text, r, False)
