#!/usr/bin/env python3
"""Refresh the vendored Unicode data in src/targa_lookalike/data.

Usage:
    python scripts/update_unicode.py            # latest published version
    python scripts/update_unicode.py 17.0.0     # a specific version

Downloads from unicode.org:
  - <v>/security/confusables.txt        (UTS #39 confusable prototypes)
  - UCD/<v>/ucd/Scripts.txt             (Script property)
  - UCD/<v>/ucd/ScriptExtensions.txt    (Script_Extensions property)
and derives two small files so the large sources need not be vendored:
  - script_aliases.txt     from PropertyValueAliases.txt (sc short -> long name)
  - default_ignorable.txt  from DerivedCoreProperties.txt (Default_Ignorable_Code_Point)

Afterwards, update the Unicode version in README.md and run the tests.
"""

from __future__ import annotations

import re
import sys
import urllib.request
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "src" / "targa_lookalike" / "data"
BASE = "https://www.unicode.org/Public"


def fetch(url: str) -> str:
    print(f"fetching {url}")
    req = urllib.request.Request(url, headers={"User-Agent": "targa-lookalike-update"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return resp.read().decode("utf-8")


def urls(version: str) -> dict[str, str]:
    if version == "latest":
        sec, ucd = f"{BASE}/security/latest", f"{BASE}/UCD/latest/ucd"
    else:
        # From Unicode 17 the security files sit under the version folder;
        # earlier versions keep them under security/<version>.
        major = int(version.split(".")[0])
        sec = f"{BASE}/{version}/security" if major >= 17 else f"{BASE}/security/{version}"
        ucd = f"{BASE}/{version}/ucd"
    return {
        "confusables.txt": f"{sec}/confusables.txt",
        "Scripts.txt": f"{ucd}/Scripts.txt",
        "ScriptExtensions.txt": f"{ucd}/ScriptExtensions.txt",
        "PropertyValueAliases.txt": f"{ucd}/PropertyValueAliases.txt",
        "DerivedCoreProperties.txt": f"{ucd}/DerivedCoreProperties.txt",
    }


def header(text: str) -> str:
    """The first two comment lines of a UCD file: its name and version/date."""
    lines = [ln for ln in text.splitlines()[:3] if ln.startswith("#")]
    return "\n".join(lines[:2])


def script_aliases(text: str) -> str:
    out = [header(text), "# Derived: Script (sc) short alias ; long name", ""]
    for line in text.splitlines():
        m = re.match(r"^sc\s*;\s*(\w+)\s*;\s*(\w+)", line)
        if m:
            out.append(f"{m.group(1)} ; {m.group(2)}")
    return "\n".join(out) + "\n"


def default_ignorable(text: str) -> str:
    out = [header(text), "# Derived: Default_Ignorable_Code_Point ranges", ""]
    for line in text.splitlines():
        body = line.split("#", 1)[0].strip()
        if not body:
            continue
        cps, prop = (p.strip() for p in body.split(";")[:2])
        if prop == "Default_Ignorable_Code_Point":
            out.append(cps)
    return "\n".join(out) + "\n"


def main() -> None:
    version = sys.argv[1] if len(sys.argv) > 1 else "latest"
    src = {name: fetch(url) for name, url in urls(version).items()}
    DATA.mkdir(parents=True, exist_ok=True)
    for name in ("confusables.txt", "Scripts.txt", "ScriptExtensions.txt"):
        (DATA / name).write_text(src[name], encoding="utf-8")
    (DATA / "script_aliases.txt").write_text(
        script_aliases(src["PropertyValueAliases.txt"]), encoding="utf-8"
    )
    (DATA / "default_ignorable.txt").write_text(
        default_ignorable(src["DerivedCoreProperties.txt"]), encoding="utf-8"
    )
    for name in sorted(p.name for p in DATA.glob("*.txt")):
        print(f"  {name}: {header((DATA / name).read_text(encoding='utf-8')).splitlines()[0:2]}")


if __name__ == "__main__":
    main()
