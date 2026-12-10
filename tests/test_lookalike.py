import random
import re
import time

import pytest

import targa_lookalike as tl

CYR_A = "а"  # CYRILLIC SMALL LETTER A
CYR_O = "о"  # CYRILLIC SMALL LETTER O
GRK_O = "ο"  # GREEK SMALL LETTER OMICRON


def test_unicode_version_is_known():
    assert re.fullmatch(r"\d+\.\d+\.\d+", tl.UNICODE_VERSION)


# skeleton / is_confusable


def test_cyrillic_letter_in_latin_name():
    assert tl.is_confusable(f"P{CYR_A}vel", "Pavel")
    assert tl.skeleton(f"P{CYR_A}vel") == tl.skeleton("Pavel")


@pytest.mark.parametrize(
    "fake, real",
    [
        ("telegrarn", "telegram"),  # rn ~ m
        ("paypa1", "paypal"),  # 1 ~ l
        ("G00GLE", "GOOGLE"),  # 0 ~ O
        (f"g{GRK_O}{CYR_O}gle", "google"),
        ("Ｐａｖｅｌ", "Pavel"),  # fullwidth letters
    ],
)
def test_known_lookalikes(fake, real):
    assert tl.is_confusable(fake, real)


def test_zero_width_characters_are_ignored():
    assert tl.is_confusable("pa​vel", "pavel")
    assert tl.is_confusable("pa­vel", "pavel")  # soft hyphen


def test_digit_zero_only_matches_capital_o():
    # confusables.txt maps 0 to O, not to o; documented in the README.
    assert not tl.is_confusable("g00gle", "google")


def test_different_names_are_not_confusable():
    assert not tl.is_confusable("Pavel", "Pablo")
    assert not tl.is_confusable("telegram", "instagram")


def test_identical_strings_are_confusable_per_uts39():
    assert tl.is_confusable("Pavel", "Pavel")


def test_case_is_kept_unless_asked():
    assert not tl.is_confusable("PAVEL", "pavel")
    assert tl.is_confusable("PAVEL", "pavel", ignore_case=True)


def test_skeleton_of_plain_ascii_word_is_stable():
    assert tl.skeleton("hello") == tl.skeleton(tl.skeleton("hello"))
    assert tl.skeleton("") == ""


# scripts / mixed_script


def test_scripts():
    assert tl.scripts("Pavel") == {"Latin"}
    assert tl.scripts(f"P{CYR_A}vel") == {"Latin", "Cyrillic"}
    assert tl.scripts("Привет") == {"Cyrillic"}
    assert tl.scripts("123 !?") == set()


@pytest.mark.parametrize("s", [f"P{CYR_A}vel", f"g{GRK_O}ogle", "Telegram Телеграм"])
def test_mixed(s):
    assert tl.mixed_script(s)


@pytest.mark.parametrize(
    "s",
    [
        "Pavel",
        "Привет",
        "Pavel 2024!",
        "東京タワー",  # Han + Katakana: Japanese
        "ひらがなとカタカナと漢字",  # Hiragana + Katakana + Han
        "한국어 漢字",  # Hangul + Han: Korean
        "Ελληνικά",
        "",
        "123",
    ],
)
def test_not_mixed(s):
    assert not tl.mixed_script(s)


# whole_script_confusables


def test_all_cyrillic_word_that_passes_for_latin():
    word = "аре"  # Cyrillic "аре"
    assert not tl.mixed_script(word)
    assert "Latin" in tl.whole_script_confusables(word)


def test_latin_word_that_cyrillic_can_fake():
    assert "Cyrillic" in tl.whole_script_confusables("scope")


def test_no_whole_script_confusable():
    assert tl.whole_script_confusables("Привет") == set()
    assert tl.whole_script_confusables("123") == set()
    assert tl.whole_script_confusables("") == set()


def test_whole_script_excludes_own_script():
    assert "Latin" not in tl.whole_script_confusables("scope")


# is_lookalike_domain


def test_lookalike_domains():
    assert tl.is_lookalike_domain("telegrarn.org", "telegram.org")
    assert tl.is_lookalike_domain(f"p{CYR_A}ypal.com", "paypal.com")


def test_punycode_domain_is_decoded():
    puny = f"p{CYR_A}ypal.com".encode("idna").decode("ascii")
    assert puny.startswith("xn--")
    assert tl.is_lookalike_domain(puny, "paypal.com")


def test_same_domain_is_not_a_lookalike():
    assert not tl.is_lookalike_domain("telegram.org", "TELEGRAM.org.")
    assert not tl.is_lookalike_domain("telegram.org", "telegram.com")
    assert not tl.is_lookalike_domain("example.com", "example.net")


def test_capital_i_spoof():
    # UTS #39 makes the capital I, not the lower-case i, confusable with l.
    assert tl.is_lookalike_domain("paypaI.com", "paypal.com")
    assert tl.is_lookalike_domain("teIegram.org", "telegram.org")
    # Upper-case letters elsewhere in the name still get their own mapping.
    assert tl.is_lookalike_domain("TEIEGRAM.ORG", "telegram.org")
    assert tl.is_lookalike_domain("teIegraM.org", "telegram.org")
    assert tl.is_lookalike_domain("telegram.org", "TEIEGRAM.ORG")
    assert not tl.is_lookalike_domain("TELEGRAM.ORG", "telegram.org")
    assert tl.is_lookalike_domain("PayPaI.com", "paypal.com")
    assert not tl.is_lookalike_domain("PAYPAL.COM", "paypal.com")


def test_ideographic_and_fullwidth_dots():
    assert tl.is_lookalike_domain("telegrarn\u3002org", "telegram.org")
    assert tl.is_lookalike_domain("telegrarn\uff0eorg", "telegram.org")
    assert tl.is_lookalike_domain("xn--pypal-4ve\uff61com", "paypal.com")
    assert not tl.is_lookalike_domain("telegram\u3002org", "telegram.org")


def test_bad_punycode_does_not_raise():
    assert not tl.is_lookalike_domain("xn--!!!.com", "example.com")


# skeleton_distance


def test_skeleton_distance():
    assert tl.skeleton_distance(f"P{CYR_A}vel", "Pavel") == 0
    assert tl.skeleton_distance("telgram", "telegram") == 1  # deletion
    assert tl.skeleton_distance("teelgram", "telegram") == 1  # adjacent swap
    assert tl.skeleton_distance("", "abc") == 3
    assert tl.skeleton_distance("abc", "") == 3


# --- impersonates -----------------------------------------------------------

ADMINS = ["binance", "Pavel Durov", "@targa_admin"]


def test_impersonates_same_name_is_not_a_match_by_default():
    assert tl.impersonates("Binance", ADMINS) is None
    assert tl.impersonates("@binance", ADMINS) is None


def test_impersonates_identical_on_request():
    m = tl.impersonates("pavel durov", ADMINS, identical=True)
    assert m == tl.Match("Pavel Durov", "identical")


def test_impersonates_confusable():
    assert tl.impersonates("Pаvel Durov", ADMINS).kind == "confusable"  # Cyrillic а
    assert tl.impersonates("b1nance", ADMINS).kind == "confusable"
    assert tl.impersonates("binanсe", ADMINS).kind == "confusable"  # Cyrillic с


def test_impersonates_separator():
    assert tl.impersonates("bin_ance", ADMINS).kind == "separator"
    assert tl.impersonates("b.i.n.a.n.c.e", ADMINS).kind == "separator"
    assert tl.impersonates("PavelDurov", ADMINS).kind == "separator"


def test_impersonates_affix():
    for name in ("binance_support", "Official Binance", "real_binance_24", "binancesupportteam", "TheBinanceAdmin"):
        m = tl.impersonates(name, ADMINS)
        assert m is not None and m.kind == "affix" and m.protected == "binance", name
    assert tl.impersonates("targa_admin_support", ADMINS).protected == "@targa_admin"


def test_impersonates_affix_with_lookalike_letters():
    assert tl.impersonates("b1nance_supp0rt", ADMINS).kind == "affix"
    assert tl.impersonates("binаnce-official", ADMINS).kind == "affix"  # Cyrillic а


def test_impersonates_typo_is_opt_in():
    assert tl.impersonates("binnance", ADMINS) is None
    assert tl.impersonates("binnance", ADMINS, max_distance=1).kind == "typo"
    assert tl.impersonates("abc", ["abd"], max_distance=1) is None  # too short


def test_impersonates_unrelated_names():
    for name in ("alice", "support", "official", "", "@", "balance", "finance team"):
        assert tl.impersonates(name, ADMINS) is None, name


def test_impersonates_custom_affixes():
    assert tl.impersonates("binance_vip", ADMINS) is None
    assert tl.impersonates("binance_vip", ADMINS, affixes=["vip"]).kind == "affix"
    assert tl.impersonates("binance_support", ADMINS, affixes=["vip"]) is None


def test_impersonates_exact_match_wins_over_typo():
    m = tl.impersonates("binance_support", ["binanse", "binance"], max_distance=1)
    assert m == tl.Match("binance", "affix")


def test_long_names_stay_fast():
    rng = random.Random(3)
    junk = "".join(rng.choice(["the", "bot", "ceo", "mod"]) for _ in range(400))
    start = time.perf_counter()
    assert tl.impersonates(junk, ["binance"], max_distance=2) is None
    assert tl.impersonates(junk + "binance" + junk, ["binance"]) == tl.Match("binance", "affix")
    assert tl.impersonates(junk + "binanse" + junk, ["binance"], max_distance=1) == tl.Match("binance", "typo")
    assert time.perf_counter() - start < 1
