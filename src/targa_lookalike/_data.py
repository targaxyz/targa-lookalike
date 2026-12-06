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
