"""The protected list: the examples and unit tests of the Rust crate,
the corpora it replays, and hostile input."""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

import targa_lookalike as tl
from targa_lookalike import Confidence, Finding, Kind, Protected

HIGH, MEDIUM, LOW = Confidence.HIGH, Confidence.MEDIUM, Confidence.LOW
HERE = Path(__file__).parent


def summary(finding):
    return None if finding is None else (finding.value, finding.reasons[0].code, finding.confidence)


def test_overview():
    protected = Protected(["Pavel Durov", "binance", "acme.com"])
    finding = protected.check_name("Pаvel Durov")  # Cyrillic "а"
    assert finding.value == "Pavel Durov"
    assert finding.confidence is HIGH
    assert finding.reasons[0].detail == "Look-alike characters: Cyrillic а (U+0430) in place of Latin a."
    finding = protected.check_username("@b1nance_support")
    assert finding.value == "binance"
    assert finding.has_reason("digit_substitution") and finding.has_reason("added_word")
    assert protected.check_domain("https://acme-careers.net/apply").reasons[0].code == "combined_domain"
    assert protected.check_domain("acme.com.evil.example").reasons[0].code == "brand_in_subdomain"
    assert protected.check_name("Pavel Petrov") is None
    assert protected.check_domain("careers.acme.com") is None


def test_findings_have_the_shared_shape():
    lst = Protected(["Pavel Durov", "binance", "acme.com"])
    found = [lst.check_name("Pаvel Durov Support"), lst.check_username("b1nance_"), lst.check_domain("acme-login.net")]
    for finding, label in zip(found, ["name", "username", "domain"]):
        assert isinstance(finding, Finding)
        assert finding.kind is Kind.LOOKALIKE and finding.label == label
        assert finding.span is None and finding.field is None and finding.reasons
        order = [tl.REASON_CODES.index(r.code) for r in finding.reasons]
        assert order == sorted(set(order))
        assert all(r.detail.endswith(".") for r in finding.reasons)


def test_json_shape():
    finding = Protected(["binance"]).check_username("b1nance")
    assert json.dumps(finding.to_dict(), separators=(",", ":"), ensure_ascii=False) == (
        '{"kind":"lookalike","label":"username","value":"binance","confidence":"high","reasons":'
        '[{"code":"digit_substitution","detail":"Digits in place of letters: digit 1 in place of Latin i."}]}'
    )


def test_reasons_name_the_characters():
    lst = Protected(["Pavel Durov"])
    finding = lst.check_name("Pаvеl Durov")
    assert finding.reasons[0].detail == (
        "Look-alike characters: Cyrillic а (U+0430) in place of Latin a, Cyrillic е (U+0435) in place of Latin e."
    )
    assert finding.reasons[1].detail == "Letters of different scripts in one name: Cyrillic, Latin."

    def detail(name):
        return lst.check_name(name).reasons[0].detail

    assert detail("Pa​vel Durov") == "Invisible characters inside the name: U+200B."
    assert detail("Pave1 Durov") == "Digits in place of letters: digit 1 in place of Latin l."
    assert detail("PaveI Durov") == "Letters that read alike: Latin I in place of Latin l."
    assert detail("Pavel Durov Official Support") == "The words “official”, “support” added to the protected name."
    assert detail("Pavel Duorv") == "One edit away from the protected name: “r” and “o” are swapped."
    assert detail("P.a.v.e.l D.u.r.o.v") == "Separators moved or changed inside the name."
    assert (
        Protected(["binance"]).check_username("b.i.n.a.n.c.e").reasons[0].detail
        == "Separators added inside the user name: “.”."
    )
    assert (
        Protected(["telegram.org"]).check_domain("telegrarn.org").reasons[0].detail
        == "Letters that read alike: “rn” in place of Latin m."
    )


def test_first_entry_and_longest_name():
    lst = Protected(["binance", "Binance Support", "binance.com"])
    assert lst.check_name("binance support") is None
    assert lst.check_name("Binance Support Team").value == "Binance Support"
    assert lst.check_username("binance_team").value == "binance"
    long = "x" * 500
    lst = Protected(["binance", "BINANCE", "", "  ", "@", long])
    assert len(lst) == 2
    assert lst.check_username("b1nance").value == "binance"
    assert lst.check_username(long) is None


def test_options():
    lst = Protected(["binance", "Pavel Durov"])
    assert lst.check_name("Pavel Durov") is None
    assert lst.check_username("@BINANCE") is None
    assert summary(lst.check_username("binanse")) == ("binance", "typo", LOW)
    assert lst.check_username("binansse") is None

    strict = lst.identical(True).max_typo_distance(0).affixes(["vip"])
    assert summary(strict.check_name("PAVEL DUROV")) == ("Pavel Durov", "identical", MEDIUM)
    assert strict.check_username("binanse") is None
    assert strict.check_username("binance_support") is None
    assert summary(strict.check_username("binance_vip")) == ("binance", "added_word", MEDIUM)
    assert summary(strict.check_name("PavelDurov")) == ("Pavel Durov", "separators", MEDIUM)
    assert summary(lst.check_name("PavelDurov")) == ("Pavel Durov", "separators", LOW)
    # The builders return a new list; the original keeps its settings.
    assert lst.check_username("binance_support") is not None

    two = lst.max_typo_distance(9)
    assert summary(two.check_name("Pavle Durow")) == ("Pavel Durov", "typo", LOW)
    assert two.check_username("binnansse") is None

    allowed = lst.allow(["Binance_Support", "@binance24"])
    assert allowed.check_username("binance_support") is None
    assert allowed.check_username("BINANCE24") is None
    assert allowed.check_username("binance_supp0rt") is not None
    assert allowed.check_username("binance25") is not None

    # The same options as keyword arguments.
    kw = Protected(["binance", "Pavel Durov"], identical=True, max_typo_distance=0, affixes=["vip"])
    assert summary(kw.check_username("binance_vip")) == ("binance", "added_word", MEDIUM)
    assert Protected(["binance"], allow=["binance_support"]).check_username("binance_support") is None


def test_weak_entries_stay_quiet():
    lst = Protected(["Anna", "Li", "joe", "Alex"])
    for name in ["Anna Support", "anna_", "Anna24", "j0e", "Alex Official", "Li 2", "Ana"]:
        finding = lst.check_name(name)
        assert finding is None or finding.confidence is LOW, name
    assert summary(lst.check_name("Аnna")) == ("Anna", "confusable_characters", MEDIUM)
    assert lst.check_name("Anno") is None
    assert lst.check_name("Alexx") is None


def test_capital_i_small_l_and_digit_one():
    lst = Protected(["Ian", "paypal", "Bill Gates"])
    assert lst.check_name("Lan") is None
    assert lst.check_name("LAN") is None
    assert summary(lst.check_name("lan")) == ("Ian", "ascii_lookalike", LOW)
    assert summary(lst.check_username("paypaI")) == ("paypal", "ascii_lookalike", HIGH)
    assert summary(lst.check_username("paypa1")) == ("paypal", "digit_substitution", HIGH)
    assert summary(lst.check_username("PAYPA1")) == ("paypal", "digit_substitution", HIGH)
    assert summary(lst.check_name("BiII Gates")) == ("Bill Gates", "ascii_lookalike", HIGH)
    assert summary(lst.check_name("B1ll Gates")) == ("Bill Gates", "digit_substitution", HIGH)
    assert summary(lst.check_name("BlLL GATES")) == ("Bill Gates", "ascii_lookalike", HIGH)


def test_decoration_is_not_a_hidden_character():
    lst = Protected(["Pavel Durov", "علیرضا"])
    assert summary(lst.check_name("Pavel Durov \U0001f468‍\U0001f4bb️")) == ("Pavel Durov", "separators", LOW)
    finding = lst.check_name("علی‌رضا")
    assert finding.confidence is LOW and not finding.has_reason("invisible_characters")
    assert summary(lst.check_name("Pavel Du‌rov")) == ("Pavel Durov", "invisible_characters", HIGH)


def test_domains_are_judged_by_registrable_domain():
    lst = Protected(["acme.co.uk", "https://www.example.org/about", "hr@example.net"])
    assert lst.check_domain("acme.co.uk") is None
    assert lst.check_domain("jobs.eu.acme.co.uk") is None
    assert lst.check_domain("HTTPS://Example.ORG:443/x?y#z") is None
    assert lst.check_domain("mail.example.net") is None
    assert lst.check_domain("acme.co.uk.example.net") is None  # under a protected domain
    assert summary(lst.check_domain("acme.ltd.uk")) == ("acme.co.uk", "tld_swap", LOW)
    assert summary(lst.check_domain("acme.co.uk.example.com")) == ("acme.co.uk", "brand_in_subdomain", HIGH)
    assert summary(lst.check_domain("example-careers.com")) == ("https://www.example.org/about", "combined_domain", MEDIUM)
    assert tl.registrable_domain("a.b.test.ck") == "b.test.ck"
    assert tl.registrable_domain("a.www.ck") == "www.ck"
    for text in ["", "acme", "10.0.0.1", "http://[2001:db8::1]/", "a b.com", "...", "@"]:
        assert lst.check_domain(text) is None, text
        assert tl.registrable_domain(text) is None, text


def test_a_name_entry_does_not_claim_domains():
    lst = Protected(["Binance", "Pavel Durov"])
    assert lst.check_domain("binance.com") is None
    assert lst.check_domain("binance.io") is None
    assert lst.check_domain("pavel-durov.com") is None
    assert summary(lst.check_domain("b1nance.com")) == ("Binance", "digit_substitution", HIGH)
    assert summary(lst.check_domain("binance-airdrop.com")) == ("Binance", "combined_domain", MEDIUM)
    lst = Protected(["john.smith"])
    assert lst.check_username("john.smith") is None
    assert lst.check_domain("john.smith") is None


def test_domain_examples():
    lst = Protected(["acme.com", "paypal.com"])

    def check(domain):
        f = lst.check_domain(domain)
        return None if f is None else (f.reasons[0].code, f.confidence)

    assert check("xn--pypal-4ve.com") == ("confusable_characters", HIGH)
    assert check("paypa1.com") == ("digit_substitution", HIGH)
    assert check("paypall.com") == ("typo", LOW)
    assert check("acmejobs.net") == ("combined_domain", MEDIUM)
    assert check("acme.cm") == ("tld_swap", MEDIUM)
    assert check("acme.de") == ("tld_swap", LOW)
    assert check("http://acme.com.evil.example/x") == ("brand_in_subdomain", HIGH)
    assert check("https://acme.com@evil.example/") == ("brand_in_userinfo", HIGH)
    assert check("https://shop.acme.com/cart") is None
    assert check("macmeyer-demo.com") is None


def test_internationalized_domains_show_both_forms():
    lst = Protected(["paypal.com", "bücher.de"])
    for text in ["xn--pypal-4ve.com", "pаypal.com", "XN--PYPAL-4VE.COM"]:
        finding = lst.check_domain(text)
        assert finding.reasons[0].code == "confusable_characters", text
        assert finding.reasons[-1].code == "punycode"
        assert finding.reasons[-1].detail == (
            "Internationalized domain name: it reads as pаypal.com and is encoded as xn--pypal-4ve.com."
        )
    assert lst.check_domain("xn--bcher-kva.de") is None
    assert lst.check_domain("BÜCHER.de") is None
    assert summary(lst.check_domain("bucher.de")) == ("bücher.de", "accent_marks", MEDIUM)


def test_scores_rank_closer_copies_higher():
    lst = Protected(["Pavel Durov", "acme.com"])

    def score(name):
        return lst.name_detail(name).score

    assert score("Pаvel Durov") > score("Pave1 Durov") > score("Pavel Durov Support") > score("Pave1 Durov Support")
    assert score("Pavel Durrov") > score("Pavel Durrov Support")
    assert abs(score("Pаvel Durov") - 0.95) < 1e-6

    def dscore(domain):
        return lst.domain_detail(domain).score

    assert dscore("acme.cm") > dscore("acme-login.com") > dscore("acme-anything.com")
    assert abs(Protected(["acme.com"]).domain_detail("acme-login.net").score - 0.70) < 1e-6
    assert abs(Protected(["telegram"]).username_detail("te1egram").score - 0.88) < 1e-6
    detail = lst.name_detail("Pаvel Durov Support Team Official 24")
    assert 0.0 < detail.score < 1.0
    assert detail.main_reason() == "confusable_characters"
    assert detail.to_finding().reasons == detail.reasons


def test_empty_and_odd_lists():
    empty = Protected([])
    assert empty.is_empty() and len(empty) == 0
    assert empty.check_name("anyone") is None
    assert len(Protected(["a", "", "b"])) == 2
    assert len(Protected("binance")) == 1  # a single string is one entry
    assert "support" in Protected.DEFAULT_AFFIXES and "careers" in Protected.DEFAULT_AFFIXES
    assert tl.PUBLIC_SUFFIX_LIST_VERSION.startswith("2026-12-08")


def _rows(name):
    return json.loads((HERE / "data" / name).read_text(encoding="utf-8"))["pairs"]


def _run(row):
    lst = Protected([row["protected"]])
    method = {"name": lst.name_detail, "username": lst.username_detail, "domain": lst.domain_detail}[row["mode"]]
    detail = method(row["candidate"])
    if detail is not None:
        assert 0.0 <= detail.score <= 1.0 and detail.reasons
        assert all(r.code in tl.REASON_CODES and r.detail for r in detail.reasons)
        assert detail.protected == row["protected"]
    return detail


def test_innocent_pairs_give_no_confident_finding():
    rows = _rows("innocent.json")
    assert len(rows) >= 300
    wrong, alarms = [], 0
    for row in rows:
        detail = _run(row)
        alarm = detail is not None and detail.confidence >= MEDIUM
        alarms += alarm
        if alarm != ("known" in row):
            wrong.append((row, detail))
    assert not wrong, wrong[:5]
    assert alarms * 50 <= len(rows)


def test_lookalikes_are_found_with_the_expected_reason():
    rows = _rows("lookalikes.json")
    assert len(rows) >= 300
    wrong, known = [], 0
    for row in rows:
        detail = _run(row)
        ok = detail is not None and detail.label == row["mode"] and detail.main_reason() == row["reason"]
        known += "known" in row
        if ok == ("known" in row):
            wrong.append((row, detail))
    assert not wrong, wrong[:5]
    assert known * 20 <= len(rows)


ODD = [
    "", " ", "@", "@@@@", ".", "...", "a.", ".a", "xn--", "xn--.com", "xn--a.xn--b.xn--c", "XN--é.com",
    "xn--99999999999999999999999999999999999999999999999999.com", "xn--099ba.com", "\0", "\0.com", "\U0010ffff",
    "​​", "‍", "́́́", "á́́️", "ﷺ", "ﷺ.ﷺ",
    "ǅİßẞﬃ", "。．｡", "0123456789", "1", "l", "I", "rn", "cl", "vv", "rnrnrnrn", "-", "--",
    "a-", "-a-", "a--b.com", "://", "http://", "http://@", "http://@/", "http://a@b@c.com:99999999999999999999/",
    "http://[", "[::1]", "1.2.3.4", "a.b.c.d.e.f.g.h.i.j.k.l.m.n.o.p.com", "com", "co.uk", "*.ck", "!www.ck",
    "www.ck", "github.io", "a b.com", "a\tb", "‮moc.elpmaxe", "\U0001f468‍\U0001f469‍\U0001f467",
    "李⼩龙", "अमित", "علی‌رضا", "\ud800", "a\udfffb.com",
]  # fmt: skip


def _check_all(lst, candidate):
    for detail in (lst.name_detail(candidate), lst.username_detail(candidate), lst.domain_detail(candidate)):
        if detail is not None:
            assert 0.0 <= detail.score <= 1.0 and detail.reasons
            assert detail.main_reason() in tl.REASON_CODES
    tl.registrable_domain(candidate)


def test_odd_inputs():
    lists = [
        Protected(ODD),
        Protected(ODD).identical(True).max_typo_distance(2).affixes(ODD).allow(ODD),
        Protected(["binance", "Pavel Durov", "acme.com", "amazon.co.uk", "例子.中国"], identical=True, max_typo_distance=2),
        Protected([]),
        Protected(["a"], affixes=[], max_typo_distance=0),
    ]
    for lst in lists:
        for a in ODD:
            _check_all(lst, a)
            for b in ODD[::11]:
                _check_all(lst, f"{a}{b}")
                _check_all(lst, f"{a}binance{b}")
                _check_all(lst, f"{a}.acme.com.{b}")
    for bad in (None, 3, b"binance"):
        assert Protected(["binance"]).check_name(bad) is None  # type: ignore[arg-type]
        assert Protected(["binance"]).check_domain(bad) is None  # type: ignore[arg-type]


def test_many_characters():
    lst = Protected(["binance", "a", "acme.com"], max_typo_distance=2)
    for cp in range(0, 0x110000, 97):
        name = f"bin{chr(cp)}ance"
        detail = lst.name_detail(name)
        assert detail is None or len(detail.reasons) <= 4, hex(cp)
        lst.username_detail(chr(cp))
        lst.domain_detail(name + ".com")


def test_hostile_input_is_bounded():
    n = 200_000
    hostile = [
        "a" * n, "1" * n, "the" * (n // 3), "supportofficialteam" * (n // 19), "ﷺ" * (n // 3),
        "́" * n, "​" * n, "m​" * (n // 2), "rn" * (n // 2), "b1nance" * (n // 7),
        "binance_" * (n // 8), "." * n, "a." * (n // 2), "-a" * (n // 2), "http://" + "a@" * (n // 2),
        "http://" + "acme.com." * 20 + "/", "https://acme.com/" + "a" * n, "xn--" + "a" * n + ".com",
        "xn--" + "a" * 100 + "-" + "9" * 100 + ".com", "a." * 120 + "acme.com.evil.example",
        "1" * 60 + "binance" + "1" * 60, "the" * 20 + "binanse" + "bot" * 20,
    ]  # fmt: skip
    lists = [
        Protected(["binance", "Pavel Durov", "acme.com", "a", "aa", "aaaaaaaa"], max_typo_distance=2),
        Protected(["binance", "a" * 40 + "b"], affixes=["a", "aa", "aaa", "1", "the", "t", "h", "e"],
                  max_typo_distance=2, identical=True),
        Protected(hostile),
    ]  # fmt: skip
    start = time.perf_counter()
    worst = 0.0
    for lst in lists:
        for s in hostile:
            t = time.perf_counter()
            _check_all(lst, s)
            worst = max(worst, time.perf_counter() - t)
    assert worst < 2.0, worst
    assert time.perf_counter() - start < 30


@pytest.mark.parametrize("typos", [1, 2])
def test_a_long_list(typos):
    import random

    rng = random.Random(7)
    names = []
    for i in range(3000):
        name = "".join(rng.choice("abcdefghijklmnopqrstuvwxyz") for _ in range(6 + rng.randrange(10))) + str(i)
        names.append(name + ".com" if i % 3 == 0 else name)
    names += ["binance", "acme.com"]
    lst = Protected(names, max_typo_distance=typos)
    assert len(lst) == len(names)
    assert lst.check_username("b1nance_support").value == "binance"
    assert lst.check_username("binanse").value == "binance"
    assert lst.check_domain("acme-careers.net").value == "acme.com"
    assert lst.check_username(names[10]) is None


def test_nfd_matches_the_unicode_normalization_test():
    from targa_lookalike._data import nfd

    path = HERE / "data" / "NormalizationTest.txt"
    if not path.exists():
        pytest.skip("tests/data/NormalizationTest.txt is not present")
    rows = 0
    for line in path.read_text(encoding="utf-8").splitlines():
        body = line.split("#", 1)[0].strip()
        if not body or body.startswith("@"):
            continue
        c = ["".join(chr(int(cp, 16)) for cp in f.split()) for f in body.split(";")[:5]]
        assert nfd(c[0]) == nfd(c[1]) == nfd(c[2]) == c[2], line
        assert nfd(c[3]) == nfd(c[4]) == c[4], line
        rows += 1
    assert rows > 15_000
