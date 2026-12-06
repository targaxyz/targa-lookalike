import re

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


def test_bad_punycode_does_not_raise():
    assert not tl.is_lookalike_domain("xn--!!!.com", "example.com")


# skeleton_distance


def test_skeleton_distance():
    assert tl.skeleton_distance(f"P{CYR_A}vel", "Pavel") == 0
    assert tl.skeleton_distance("telgram", "telegram") == 1  # deletion
    assert tl.skeleton_distance("teelgram", "telegram") == 1  # adjacent swap
    assert tl.skeleton_distance("", "abc") == 3
    assert tl.skeleton_distance("abc", "") == 3
