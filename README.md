# targa-lookalike

[![PyPI](https://img.shields.io/pypi/v/targa-lookalike)](https://pypi.org/project/targa-lookalike/)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)](https://pypi.org/project/targa-lookalike/)
[![Tests](https://github.com/targaxyz/targa-lookalike-py/actions/workflows/test.yml/badge.svg)](https://github.com/targaxyz/targa-lookalike-py/actions/workflows/test.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

Detect fake staff accounts, copycat usernames and look-alike domains in Python.

A platform (a chat app, a dating app, a job board, a marketplace) lists the
names it protects: its staff and admins, its brand, the employers that post on
it, its own domains. For any display name, username or domain, `Protected`
says which entry it copies, how sure it is, and why, in plain words. A fake
"Pаvel Durov" (with a Cyrillic "а"), "b1nance_support" or
"acme-careers.net" reads like the real thing to a person; this library
catches them and stays quiet on honest namesakes.

Underneath are the building blocks, usable on their own: the public data and
methods of [Unicode Technical Standard #39](https://www.unicode.org/reports/tr39/)
(confusable skeletons, script detection, mixed-script and whole-script checks),
a host name comparison, and the one-call check `impersonates`.

Python 3.10 and up, pure Python, fully typed. One dependency,
[targa-finding](https://github.com/targaxyz/targa-finding-py), the result type
shared by the Targa tools. The same checks, with the same answers, in Rust:
[targa-lookalike-rs](https://github.com/targaxyz/targa-lookalike-rs); the
building blocks in JavaScript:
[targa-lookalike-js](https://github.com/targaxyz/targa-lookalike-js).

## Install

```sh
pip install targa-lookalike
```

## Example

```python
from targa_lookalike import Protected

protected = Protected(["Pavel Durov", "binance", "acme.com"])

f = protected.check_name("Pаvel Durov")                # Cyrillic "а"
f.value, f.confidence                                  # ('Pavel Durov', <Confidence.HIGH: 'high'>)
f.reasons[0].detail    # 'Look-alike characters: Cyrillic а (U+0430) in place of Latin a.'

f = protected.check_username("@b1nance_support")
[r.code for r in f.reasons]                            # ['digit_substitution', 'added_word']

protected.check_domain("https://acme-careers.net/apply").reasons[0].code   # 'combined_domain'
protected.check_domain("acme.com.evil.example").reasons[0].code                 # 'brand_in_subdomain'

protected.check_name("Pavel Petrov")      # None: somebody else
protected.check_domain("careers.acme.com")  # None: the real thing
```

Each result is a `Finding` (from targa-finding, re-exported here): kind
`Kind.LOOKALIKE`, label `name`, `username` or `domain`, the protected entry as
the value, a `Confidence` and reasons with stable codes. `f.to_dict()` gives
the same JSON as the Rust crate.

## The protected list

| Method | What it does |
|---|---|
| `Protected(names, *, max_typo_distance=1, affixes=None, allow=(), identical=False)` | Builds the list. Entries may be display names, usernames (with or without "@"), brands and domains, in any mix. Empty entries and entries over 128 characters are skipped. |
| `check_name(text)` | Does this display name copy an entry? A `Finding` with label `name`, or `None`. |
| `check_username(text)` | Does this username (handle) copy an entry? A leading "@" is ignored. Label `username`. |
| `check_domain(text)` | Does this host name or URL copy an entry? Compared by registrable domain; a protected domain and its subdomains are never findings. Label `domain`. `None` also when the input holds no domain name. |
| `name_detail`, `username_detail`, `domain_detail` | The same, as a `Detail` with a closeness `score` from 0.0 to 1.0 for ranking a review queue (not a probability). `detail.to_finding()`. |
| `max_typo_distance(n)`, `affixes(words)`, `allow(names)`, `identical(on)` | A copy of the list with that option changed, as the keyword arguments set it. |
| `len(protected)`, `is_empty()` | Number of entries. |
| `Protected.DEFAULT_AFFIXES` | The words looked for around a protected name: "support", "official", "team", "hr", "careers", "login" and the like. |
| `registrable_domain(text)` | The part of a host someone registers: `"https://login.acme.co.uk/x"` gives `"acme.co.uk"`. |
| `REASON_CODES` | Every reason code, strongest first. |
| `PUBLIC_SUFFIX_LIST_VERSION` | The snapshot of the bundled Public Suffix List. |

An entry with a dot whose ending is in the Public Suffix List ("acme.com",
"shop.acme.co.uk", "https://acme.com/about") is a domain: its registrable
domain and every subdomain of it are never findings, and its name ("acme") is
what other domains are compared with. Every other entry is a name;
`check_domain` compares domains with it too, but a domain that is exactly the
name ("acme.net" for "Acme") is not a finding, because the list does not say
which domains are yours. List your real domains.

### Options

- `max_typo_distance`: edits that still count as a typo: 0 turns typos off,
  1 (default), 2 at most. Two edits apply only to entries of ten letters or
  more; entries below five letters and weak entries get none.
- `affixes`: replaces `DEFAULT_AFFIXES`. An empty list turns added words
  off; digits around a name are always noticed.
- `allow`: names that are fine: a candidate equal to one of them (ignoring
  case and "@") is never a finding, nor a domain on it or any subdomain.
  Use it for the real support handle or a regional domain.
- `identical`: also report a candidate equal to an entry, ignoring case. Turn
  it on for display names, where you already know the account is another
  one; leave it off for usernames, where the same handle is the same account.

### What it finds

| Code | Meaning |
|---|---|
| `brand_in_userinfo` | A protected domain written before the "@" of a URL that goes elsewhere. |
| `brand_in_subdomain` | A protected domain or name used as a subdomain of another domain. |
| `confusable_characters` | Characters of another script or shape in place of the real ones. |
| `invisible_characters` | Zero-width or other invisible characters between the letters. |
| `digit_substitution` | Digits in place of letters: "adm1n", "supp0rt". |
| `ascii_lookalike` | Plain letters that read alike: "rn" for "m", capital "I" for "l". |
| `typo` | One or two edits away: a letter doubled, dropped, swapped or changed. |
| `combined_domain` | The protected name plus other words, in a different domain. |
| `added_word` | A word such as "support" or "official" added to the name. |
| `accent_marks` | Accent marks added or removed. |
| `letter_variant` | Another way to write the same letter: Persian "ی" for Arabic "ي", dotless "ı" for "i". |
| `separators` | Dots, underscores, hyphens or spaces added, removed or moved. |
| `tld_swap` | The same name under a different ending: ".co" for ".com". |
| `added_digits` | Digits added before or after the name. |
| `identical` | The same name, ignoring case. Only with `identical=True`. |
| `mixed_script` | Extra detail: the candidate mixes scripts in one name. |
| `punycode` | Extra detail: the domain is internationalized; both forms are shown. |

### Confidence and false alarms

Real people share names and short names collide, so the checks hold back
where honest strings look the same:

- **Weak entries.** An entry of three letters or fewer, or a single common
  first name ("Anna", "Alex"): only look-alike and invisible characters reach
  `MEDIUM`; everything else is `LOW`, and there is no typo matching.
- **Typos.** None below five letters; one edit for five to nine letters; two
  from ten (when allowed). For names and usernames a typo alone is always
  `LOW` ("Maria Garcia" and "Mario Garcia"). For domains a doubled, undoubled
  or swapped letter in a name of eight letters or more is `MEDIUM`
  ("microsooft.com"); other typos are `LOW`.
- **Other spellings of one name.** In display names, accents ("José",
  "Jose"), keyboard variants and separators removed or moved ("Mary Ann",
  "Maryann") are `LOW`, or `MEDIUM` with `identical=True`.
- **Digits, edges and one separator.** "anna_", "johnsmith1", "john.smith"
  are `LOW`; three or more separators added ("b.i.n.a.n.c.e") are `MEDIUM`.
- **Words glued to short names.** "teammate" is not "mate" plus a word:
  `LOW` for entries of four letters or fewer; `MEDIUM` with a separator or
  for longer entries.
- **Letter pairs.** "rn" for "m" and "vv" for "w" count with confidence only
  for entries of seven letters or more, "cl" for "d" from eight.
- **A capital "L" is not an "I".** "Lan" does not match "Ian".
- **Brand inside a longer word.** "macmeyer-demo.com" does not contain "acme".
- **The same name under another ending.** "acme.de" beside "acme.com" is
  `LOW`; `MEDIUM` only when the ending is one edit from a protected one
  (".co", ".cm" for ".com").

The replayed corpora come from
[targa-testdata](https://github.com/targaxyz/targa-testdata), shared by the
Rust, Python and JavaScript ports: `tests/data/innocent.json` (499 honest
pairs, none gives a `MEDIUM` or `HIGH` finding except the one marked `known`)
and `tests/data/lookalikes.json` (447 copies, each found with the expected main
reason except the five marked `known`). `tests/parity.json` holds about 4,400 answers
recorded from the Rust crate (both corpora, its unit tests, the profiles of
the targa-testdata profile corpora, hostile input); the Python package gives the same
answer to every one.

### Limits and cost

- Candidates are cut at 128 characters and comparison keys at 512;
  `check_domain` reads at most the first 4,096 characters and accepts hosts of
  at most 255. Every check runs in bounded time on any input (the tests run
  200,000-character hostile strings).
- A check does not slow down as the list grows: identical, look-alike,
  separator and added-word matches are dictionary look-ups. Building the list
  costs about 0.1 ms per entry with the default typo setting; with
  `max_typo_distance=2`, entries of ten letters or more store one hash per
  pair of letters, so a list of tens of thousands of long entries takes
  seconds to build and some hundreds of megabytes.
- The checks compare strings. They do not know which account is the real
  one: skip your own staff's accounts (by account id, or with `allow`)
  before acting on a finding.

## The building blocks

```python
import targa_lookalike as tl

# The one-call check behind earlier versions: a Match or None.
admins = ["binance", "Pavel Durov"]
tl.impersonates("binance_support", admins)   # Match(protected='binance', kind='affix')
tl.impersonates("b1nance", admins)           # Match(protected='binance', kind='confusable')
tl.impersonates("alice", admins)             # None

tl.is_confusable("Pаvel", "Pavel")      # True (Cyrillic "а")
tl.mixed_script("Pаvel")                # True
tl.scripts("Pаvel")                     # {'Latin', 'Cyrillic'}

tl.is_lookalike_domain("telegrarn.org", "telegram.org")      # True: "rn" reads as "m"
tl.is_lookalike_domain("xn--pypal-4ve.com", "paypal.com")    # True (punycode)
tl.whole_script_confusables("аре")      # {'Latin'} (all Cyrillic letters)
tl.skeleton_distance("telgram", "telegram")   # 1
```

| Function | What it returns |
|---|---|
| `skeleton(s)` | The UTS #39 skeleton of `s`, for comparison only. |
| `is_confusable(a, b, *, ignore_case=False)` | `True` when `a` and `b` share a skeleton. Identical strings count; check `a != b` for imitations. |
| `scripts(s)` | The set of scripts used, ignoring digits, punctuation and marks. |
| `mixed_script(s)` | `True` when the UTS #39 resolved script set is empty. Japanese and Korean script combinations are allowed. |
| `whole_script_confusables(s)` | Other scripts in which every letter of `s` has a look-alike. |
| `is_lookalike_domain(a, b)` | `True` when two different host names have the same skeleton. |
| `skeleton_distance(a, b)` | Edit distance between the two skeletons (swaps of adjacent letters count as one). |
| `impersonates(name, protected, *, identical=False, max_distance=0, affixes=None)` | A `Match(protected, kind)` when `name` passes for one of the `protected` names, else `None`. `kind` is `"identical"`, `"confusable"`, `"separator"`, `"affix"` or `"typo"`. |
| `DEFAULT_AFFIXES` | The words `impersonates` ignores around a name ("support", "official", "admin", ...). |
| `UNICODE_VERSION` | The version of the bundled Unicode data. |

## Catching fake admins in a Telegram bot

Scammers join a group with a name that copies an admin, then message members
privately. Check each new member against your admins' usernames and display
names:

```python
import targa_lookalike as tl

def is_fake_admin(member_id, username, display_name, admins):
    """admins: list of (user_id, username, display_name) for the real admins."""
    if any(member_id == admin_id for admin_id, _, _ in admins):
        return None                                   # a real admin
    usernames = [u for _, u, _ in admins if u]
    names = [n for _, _, n in admins if n]
    return (
        tl.impersonates(username or "", usernames)
        # a different account with the very same display name is a copy too
        or tl.impersonates(display_name, names, identical=True)
    )
```

It works the same in aiogram, python-telegram-bot or any other framework:
call it from your new-member handler and mute, ban or warn on a match.
`impersonates` reports typos ("binnance") only when you pass `max_distance=1`
or more, because short names collide with ordinary words.

## Limits

- It compares strings. It is not a spam filter, a phishing detector or a
  moderation system, and it does not know which names or domains are real.
  You supply the names to protect and decide what to do with a match.
- A skeleton is for comparison, never for display.
- The UTS #39 functions follow `confusables.txt` exactly and add no mappings
  of their own. Some pairs people consider look-alikes are not in it: the
  digit `0` matches capital `O` but not lowercase `o`, so
  `is_confusable("g00gle", "google")` is `False`. `impersonates` is looser on
  purpose: it ignores case and treats `1`, `l` and `I` as one letter.
- `impersonates` does not know who owns a name. Compare account ids before
  you act on a match, or your real admins will match themselves.
- `mixed_script` flags whole words from two scripts too ("Telegram Телеграм");
  split on spaces first if you want to check word by word.
- `whole_script_confusables` is a per-letter approximation: it says another
  script *could* imitate the string, not that a real word exists there.
- `skeleton_distance` has no built-in threshold. Short names collide with
  ordinary words quickly, so pick a cut-off that fits your data.
- Look-alikes made from pictures, emoji or a different spelling of a name are
  out of scope.

## Alternatives

- [`confusable_homoglyphs`](https://pypi.org/project/confusable_homoglyphs/):
  reports which characters in a string are confusable and with what. A good
  fit when you want to explain a single string rather than compare two.
- [PyICU](https://pypi.org/project/PyICU/) (`SpoofChecker`): the reference
  implementation of UTS #39. Choose it when you already depend on ICU and
  want its restriction levels.
- This library: pure Python with no dependencies, compares two strings, and
  adds the impersonation check for usernames and display names.

## Data files

The package bundles data files from the Unicode Character Database and UTS #39,
**Unicode version 18.0.0**, in `src/targa_lookalike/data/`:
`confusables.txt`, `Scripts.txt`, `ScriptExtensions.txt`, plus small files
derived from `PropertyValueAliases.txt`, `DerivedCoreProperties.txt`,
`CaseFolding.txt` and `UnicodeData.txt` (`case_folding.txt`,
`decomposition.txt`, `alnum.txt`, `marks.txt`; the same files as the Rust
crate, so `Protected` gives the same answers on every Python version).
They are © Unicode, Inc. and used under the Unicode License v3, included in
[LICENSE-UNICODE](LICENSE-UNICODE).

**The Public Suffix List**, snapshot **2026-12-08** (`PUBLIC_SUFFIX_LIST_VERSION`
at run time), is stored unchanged as `public_suffix_list.dat`. Wildcard rules,
exception rules, internationalized suffixes and the private section (hosting
platforms such as "github.io") are all used. Refresh it when you release:
`python scripts/update_psl.py && pytest`, then update the date above.

To refresh them after a new Unicode release:

```sh
python scripts/update_unicode.py          # or: python scripts/update_unicode.py 18.0.0
pytest
```

The script also stores the Unicode normalization test in `tests/data/`, which
the tests replay against the bundled NFD. Then update the version above.

## Development

```sh
python -m venv .venv
.venv/bin/pip install -e '.[test]'
.venv/bin/pytest
```

## License

MIT, see [LICENSE](LICENSE). Unicode data under the Unicode License v3, see
[LICENSE-UNICODE](LICENSE-UNICODE). The Public Suffix List
(`src/targa_lookalike/data/public_suffix_list.dat`) is distributed unchanged
under the Mozilla Public License 2.0; the notice is at the top of the file.

Built and used by [Targa](https://targa.dev)
