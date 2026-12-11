# Changelog

All notable changes to this package. Versions follow [semantic versioning](https://semver.org).

## 0.3.0 (2026-12-11)

Everything in 0.2.1 is unchanged and gives the same answers; this release
adds the protected list of the Rust crate targa-lookalike 0.3.0, with the
same answers (about 4,400 recorded Rust answers are replayed by the tests).

- `Protected`: a reusable list of the names, usernames and domains you
  protect, with `check_name`, `check_username` and `check_domain`, and the
  options `max_typo_distance`, `affixes`, `allow` and `identical`
- Findings in the shared Targa shape: each check returns a
  `targa_finding.Finding` (kind `LOOKALIKE`, label `name`, `username` or
  `domain`, the protected entry as the value, a confidence, reasons with
  stable codes and a plain sentence naming the characters, words or edit)
- `Detail` from `name_detail`, `username_detail` and `domain_detail`: the same
  result with a closeness score for ranking
- Domain checks by registrable domain with a bundled snapshot of the Public
  Suffix List (2026-12-08); `registrable_domain` and
  `PUBLIC_SUFFIX_LIST_VERSION`
- `REASON_CODES`; `Finding`, `Kind`, `Confidence`, `Span` and `Reason`
  re-exported
- New dependency: targa-finding
- Bundled `case_folding.txt`, `decomposition.txt`, `alnum.txt` and `marks.txt`
  (Unicode 18.0.0), so the protected list gives the same answers on every
  Python version; `scripts/update_psl.py`
- Licence expression now names the bundled data: MIT AND Unicode-3.0 AND MPL-2.0

## 0.2.1 (2026-12-10)

- Catch all-caps capital-I domain spoofs
- Catch capital-I and ideographic-dot domain spoofs
- Linear affix cores

## 0.2.0 (2026-12-08)

- Impersonates() for copied usernames and display names
- Llms.txt and context7.json

## 0.1.0 (2026-12-06)

- Look-alike name and domain detection on Unicode UTS #39 data
