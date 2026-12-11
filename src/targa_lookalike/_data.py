"""Loaders for the vendored Unicode data files. Everything is parsed once, lazily."""

from __future__ import annotations

import re
from bisect import bisect_right
from functools import lru_cache
from importlib import resources


def _read(name: str) -> str:
    return resources.files("targa_lookalike").joinpath("data", name).read_text(encoding="utf-8")


def _rows(name: str) -> list[list[str]]:
    """Data lines of a UCD-style file, split on ';', comments stripped."""
    rows = []
    for line in _read(name).splitlines():
        body = line.split("#", 1)[0].strip().lstrip("﻿")
        if body:
            rows.append([f.strip() for f in body.split(";")])
    return rows


def _range(field: str) -> tuple[int, int]:
    lo, _, hi = field.partition("..")
    return int(lo, 16), int(hi or lo, 16)


class _RangeMap:
    """Code point -> value, for sorted non-overlapping ranges."""

    def __init__(self, items: list[tuple[int, int, object]]) -> None:
        items.sort(key=lambda t: t[0])
        self._starts = [lo for lo, _, _ in items]
        self._items = items

    def get(self, cp: int, default: object = None) -> object:
        i = bisect_right(self._starts, cp) - 1
        if i >= 0:
            lo, hi, value = self._items[i]
            if lo <= cp <= hi:
                return value
        return default


@lru_cache(maxsize=None)
def unicode_version() -> str:
    m = re.search(r"^# Version: (\S+)", _read("confusables.txt"), re.M)
    return m.group(1) if m else "unknown"


@lru_cache(maxsize=None)
def confusables() -> dict[str, str]:
    """Source character -> prototype string (UTS #39 confusables.txt)."""
    table: dict[str, str] = {}
    for row in _rows("confusables.txt"):
        src = chr(int(row[0], 16))
        table[src] = "".join(chr(int(cp, 16)) for cp in row[1].split())
    return table


@lru_cache(maxsize=None)
def _default_ignorable() -> _RangeMap:
    return _RangeMap([(*_range(r[0]), True) for r in _rows("default_ignorable.txt")])


def is_default_ignorable(cp: int) -> bool:
    return bool(_default_ignorable().get(cp, False))


@lru_cache(maxsize=None)
def script_aliases() -> dict[str, str]:
    """Short script code (Latn) -> long name (Latin)."""
    return {r[0]: r[1] for r in _rows("script_aliases.txt")}


@lru_cache(maxsize=None)
def _scripts() -> _RangeMap:
    return _RangeMap([(*_range(r[0]), r[1]) for r in _rows("Scripts.txt")])


def script_of(cp: int) -> str:
    """Long Script property value, e.g. 'Latin'; 'Unknown' when unassigned."""
    return str(_scripts().get(cp, "Unknown"))


@lru_cache(maxsize=None)
def _extensions() -> _RangeMap:
    names = script_aliases()
    return _RangeMap(
        [(*_range(r[0]), frozenset(names.get(s, s) for s in r[1].split())) for r in _rows("ScriptExtensions.txt")]
    )


def script_extensions(cp: int) -> frozenset[str]:
    """Script_Extensions as long names; falls back to the Script property."""
    ext = _extensions().get(cp)
    if isinstance(ext, frozenset):
        return ext
    return frozenset((script_of(cp),))


# --- Tables for the protected-list checks --------------------------------
#
# These come from the same derived files as the Rust crate, so that NFD,
# case folding and the letter tests give the same answers on every Python
# version (Python's own `unicodedata` follows the Unicode version of the
# interpreter).


class _Spans:
    """Membership in sorted, non-overlapping code point ranges."""

    def __init__(self, ranges: list[tuple[int, int]]) -> None:
        ranges.sort()
        merged: list[tuple[int, int]] = []
        for lo, hi in ranges:
            if merged and merged[-1][1] + 1 >= lo:
                merged[-1] = (merged[-1][0], max(merged[-1][1], hi))
            else:
                merged.append((lo, hi))
        self._lo = [lo for lo, _ in merged]
        self._hi = [hi for _, hi in merged]

    def __contains__(self, cp: int) -> bool:
        i = bisect_right(self._lo, cp) - 1
        return i >= 0 and cp <= self._hi[i]


@lru_cache(maxsize=None)
def _alnum() -> _Spans:
    return _Spans([_range(r[0]) for r in _rows("alnum.txt")])


def is_alnum(ch: str) -> bool:
    """A letter or a number, as Python's ``str.isalnum`` sees it."""
    return ord(ch) in _alnum()


@lru_cache(maxsize=None)
def _marks() -> _Spans:
    return _Spans([_range(r[0]) for r in _rows("marks.txt")])


def is_mark(ch: str) -> bool:
    """A combining mark: General_Category Mn, Mc or Me."""
    return ord(ch) in _marks()


@lru_cache(maxsize=None)
def case_folding() -> dict[str, str]:
    """Full case folding (statuses C and F), for characters it changes."""
    return {chr(int(r[0], 16)): "".join(chr(int(c, 16)) for c in r[1].split()) for r in _rows("case_folding.txt")}


@lru_cache(maxsize=None)
def _decomposition() -> tuple[dict[str, str], dict[str, int]]:
    direct: dict[str, list[str]] = {}
    ccc: dict[str, int] = {}
    for r in _rows("decomposition.txt"):
        ch = chr(int(r[0], 16))
        cls = int(r[1])
        if cls:
            ccc[ch] = cls
        if len(r) > 2 and r[2]:
            direct[ch] = [chr(int(c, 16)) for c in r[2].split()]

    def expand(ch: str) -> str:
        parts = direct.get(ch)
        if parts is None:
            return ch
        return "".join(expand(p) for p in parts)

    return {ch: expand(ch) for ch in direct}, ccc


def decomposition(ch: str) -> str | None:
    """Full canonical decomposition of one character, Hangul syllables excepted."""
    return _decomposition()[0].get(ch)


def combining_class(ch: str) -> int:
    """Canonical_Combining_Class; 0 for starters."""
    return _decomposition()[1].get(ch, 0)


_S_BASE, _L_BASE, _V_BASE, _T_BASE = 0xAC00, 0x1100, 0x1161, 0x11A7
_T_COUNT = 28
_N_COUNT = 21 * _T_COUNT
_S_COUNT = 19 * _N_COUNT


def nfd(s: str) -> str:
    """Normalization Form D with the bundled data: canonical decomposition,
    then canonical ordering."""
    if s.isascii():
        return s
    table, ccc = _decomposition()
    out: list[str] = []
    marks: list[tuple[int, str]] = []

    def put(ch: str) -> None:
        cls = ccc.get(ch, 0)
        if cls == 0:
            if marks:
                marks.sort(key=lambda m: m[0])  # stable
                out.extend(m[1] for m in marks)
                marks.clear()
            out.append(ch)
        else:
            marks.append((cls, ch))

    for ch in s:
        cp = ord(ch)
        if cp < 0x80:
            put(ch)
        elif _S_BASE <= cp < _S_BASE + _S_COUNT:
            index = cp - _S_BASE
            put(chr(_L_BASE + index // _N_COUNT))
            put(chr(_V_BASE + (index % _N_COUNT) // _T_COUNT))
            if index % _T_COUNT:
                put(chr(_T_BASE + index % _T_COUNT))
        else:
            parts = table.get(ch)
            if parts is None:
                put(ch)
            else:
                for part in parts:
                    put(part)
    if marks:
        marks.sort(key=lambda m: m[0])
        out.extend(m[1] for m in marks)
    return "".join(out)


def casefold(s: str) -> str:
    """Full Unicode case folding with the bundled data, as ``str.casefold``."""
    if s.isascii():
        return s.lower()
    table = case_folding()
    return "".join(table.get(ch, ch) for ch in s)


@lru_cache(maxsize=None)
def deciding_script(ch: str) -> str | None:
    """The character's script, or None for Common, Inherited and unassigned."""
    sc = script_of(ord(ch))
    return None if sc in ("Common", "Inherited", "Unknown") else sc


@lru_cache(maxsize=None)
def public_suffixes() -> tuple[str, int, dict[str, int]]:
    """The Public Suffix List: (version, deepest rule in labels, name -> flags).

    Flags: 1 = the name is a suffix, 2 = every name one label below it is a
    suffix (a ``*.`` rule), 4 = an exception to a ``*.`` rule (a ``!`` rule),
    8 = the rule comes from the private section of the list. Names are
    lower-case and in Normalization Form D."""
    text = _read("public_suffix_list.dat")
    version = "unknown"
    rules: dict[str, int] = {}
    private = False
    deepest = 1
    for line in text.splitlines():
        if version == "unknown" and line.startswith("// VERSION:"):
            version = line[len("// VERSION:") :].strip()
        if "===BEGIN PRIVATE DOMAINS===" in line:
            private = True
        parts = line.split()
        rule = parts[0] if parts else ""
        if not rule or rule.startswith("//"):
            continue
        if rule.startswith("!"):
            name, flag = rule[1:], 4
        elif rule.startswith("*."):
            name, flag = rule[2:], 2
        else:
            name, flag = rule, 1
        name = nfd(name.lower())
        deepest = max(deepest, name.count(".") + 1 + (flag == 2))
        rules[name] = rules.get(name, 0) | flag | (8 if private else 0)
    return version, deepest, rules
