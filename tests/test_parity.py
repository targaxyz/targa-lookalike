"""Replays answers recorded from the Rust crate targa-lookalike 0.3.0.

``parity.json`` holds about 4,400 inputs (see its "about" line) with the
Rust answer to each. Every one must come out the same: label, value,
confidence and reasons (codes and sentences) exactly, the score within
1e-5 (Rust computes it in 32 bits).
"""

from __future__ import annotations

import json
from pathlib import Path

import targa_lookalike as tl

CASES = json.loads((Path(__file__).parent / "parity.json").read_text(encoding="utf-8"))["cases"]


def run(case):
    if case["mode"] == "registrable":
        return tl.registrable_domain(case["candidate"])
    o = case["options"]
    p = tl.Protected(case["protected"])
    if "max_typo_distance" in o:
        p = p.max_typo_distance(o["max_typo_distance"])
    if "affixes" in o:
        p = p.affixes(o["affixes"])
    if "allow" in o:
        p = p.allow(o["allow"])
    if o.get("identical"):
        p = p.identical(True)
    detail = {"name": p.name_detail, "username": p.username_detail, "domain": p.domain_detail}[case["mode"]](
        case["candidate"]
    )
    if detail is None:
        return None
    return {"score": detail.score, "finding": detail.to_finding().to_dict()}


def same(got, want) -> bool:
    if got is None or want is None or isinstance(want, str):
        return got == want
    return got["finding"] == want["finding"] and abs(got["score"] - want["score"]) < 1e-5


def test_matches_the_rust_crate():
    wrong = []
    for case in CASES:
        got = run(case)
        if not same(got, case["expected"]):
            wrong.append(f"{case['mode']} {case['candidate']!r} vs {case.get('protected')} {case.get('options')}:\n"
                         f"  python {got}\n  rust   {case['expected']}")
    assert len(CASES) > 4000
    assert not wrong, f"{len(wrong)} of {len(CASES)} differ:\n" + "\n".join(wrong[:20])
