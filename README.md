# targa-lookalike

[![PyPI](https://img.shields.io/pypi/v/targa-lookalike)](https://pypi.org/project/targa-lookalike/)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)](https://pypi.org/project/targa-lookalike/)
[![Tests](https://github.com/targaxyz/targa-lookalike-py/actions/workflows/test.yml/badge.svg)](https://github.com/targaxyz/targa-lookalike-py/actions/workflows/test.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

Detect fake admins, copycat usernames and look-alike domains in Python.

A fake admin called "Pаvel" (with a Cyrillic "а") or a link to "telegrarn.org"
reads the same as the real thing to a person. This library tells you when two
strings can pass for each other, using the public data and methods of
[Unicode Technical Standard #39](https://www.unicode.org/reports/tr39/)
(Unicode Security Mechanisms):

- **Confusable skeletons**: strings that look alike share a skeleton.
- **Script detection**: which scripts (Latin, Cyrillic, Greek, ...) a string uses.
- **Mixed-script check**: a single name mixing scripts that are not normally
  written together.
- **Whole-script confusables**: a word written entirely in one script that can
  pass for another, such as an all-Cyrillic "аре".
- **Domain comparison**: two different hosts that look the same, punycode included.
- **Impersonation check**: does a username or display name copy one of the
  names you protect? Catches look-alike letters, added separators, and words
  like "support" or "official" around the name.

Zero runtime dependencies, Python 3.10 and up, fully typed. For JavaScript and
TypeScript, the same library with the same answers:
[targa-lookalike-js](https://github.com/targaxyz/targa-lookalike-js).

## Install

```sh
pip install targa-lookalike
```

## Examples

```python
import targa_lookalike as tl

# Is this new member copying an admin or your brand?
admins = ["binance", "Pavel Durov"]
tl.impersonates("binance_support", admins)   # Match(protected='binance', kind='affix')
tl.impersonates("b1nance", admins)           # Match(protected='binance', kind='confusable')
tl.impersonates("Pаvel Durov", admins)       # Match(protected='Pavel Durov', kind='confusable')
tl.impersonates("alice", admins)             # None

# A Telegram display name with a Cyrillic "а"
tl.is_confusable("Pаvel", "Pavel")      # True
tl.mixed_script("Pаvel")                # True
tl.scripts("Pаvel")                     # {'Latin', 'Cyrillic'}

# A look-alike domain: "rn" reads as "m"
tl.is_lookalike_domain("telegrarn.org", "telegram.org")      # True
tl.is_lookalike_domain("xn--pypal-4ve.com", "paypal.com")    # True (punycode)
tl.is_lookalike_domain("paypaI.com", "paypal.com")           # True (capital i)
tl.is_lookalike_domain("telegram.org", "TELEGRAM.org")       # False, same domain

# A word in one script that can pass for another
tl.whole_script_confusables("аре")      # {'Latin'}  (all Cyrillic letters)

# Typos on top of look-alikes: you choose the cut-off
tl.skeleton_distance("telgram", "telegram")   # 1
```

## API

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

## Unicode data

The package bundles data files from the Unicode Character Database and UTS #39,
**Unicode version 18.0.0**, in `src/targa_lookalike/data/`:
`confusables.txt`, `Scripts.txt`, `ScriptExtensions.txt`, plus two small files
derived from `PropertyValueAliases.txt` and `DerivedCoreProperties.txt`.
They are © Unicode, Inc. and used under the Unicode License v3, included in
[LICENSE-UNICODE](LICENSE-UNICODE).

To refresh them after a new Unicode release:

```sh
python scripts/update_unicode.py          # or: python scripts/update_unicode.py 18.0.0
pytest
```

Then update the version above.

## Development

```sh
python -m venv .venv
.venv/bin/pip install -e '.[test]'
.venv/bin/pytest
```

## License

MIT, see [LICENSE](LICENSE). Unicode data under the Unicode License v3, see
[LICENSE-UNICODE](LICENSE-UNICODE).

Made by [Targa](https://targa.dev), the Telegram anti-spam bot.
