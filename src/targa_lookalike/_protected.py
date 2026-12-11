"""A reusable list of protected names, user names and domains."""

from __future__ import annotations

from bisect import bisect_left
from dataclasses import dataclass
from typing import Iterable

from targa_finding import Confidence, Finding, Kind, Reason

from . import _data, _host
from ._data import casefold
from ._engine import MAX_CHARS, Affixes, Hit, HitKind, Index, is_letter, prefix_distance
from ._explain import Facts, SwapClass, describe, explain, hidden
from ._host import Host

#: Every reason code a finding of the protected-list checks can carry,
#: strongest evidence first. A finding lists its reasons in this order, so
#: the first reason is the main one.
REASON_CODES: tuple[str, ...] = (
    "brand_in_userinfo",
    "brand_in_subdomain",
    "confusable_characters",
    "invisible_characters",
    "digit_substitution",
    "ascii_lookalike",
    "typo",
    "combined_domain",
    "added_word",
    "accent_marks",
    "letter_variant",
    "separators",
    "tld_swap",
    "added_digits",
    "identical",
    "mixed_script",
    "punycode",
)
_ORDER = {code: i for i, code in enumerate(REASON_CODES)}

#: Words imitators add around a protected name, a user name or a brand in a
#: domain, used by ``Protected`` unless ``affixes()`` replaces them.
PROTECTED_AFFIXES: tuple[str, ...] = (
    # The words `impersonates` has always ignored.
    "support", "official", "admin", "administrator", "help", "helpdesk",
    "helper", "team", "real", "the", "mod", "moderator", "service",
    "care", "desk", "staff", "agent", "manager", "ceo", "owner", "founder",
    "customer", "customercare", "assistance", "assist", "verify",
    "verified", "security", "recovery", "claim", "airdrop", "bot",
    # Staff and company roles.
    "hr", "jobs", "job", "careers", "career", "recruiting", "recruitment",
    "recruiter", "hiring", "talent", "admins", "mods", "moderation",
    "services", "customerservice", "customersupport", "supportteam",
    "billing", "payments", "payment", "pay", "refund", "refunds",
    "sales", "office", "hq", "center", "centre", "community", "channel", "news", "info",
    "contact",
    "trust", "safety", "legal", "compliance", "abuse", "partner", "partners",
    # Accounts and sign-in.
    "login", "signin", "logon", "auth", "sso", "account", "accounts",
    "secure", "verification", "confirm", "update", "alert", "alerts",
    "notice", "portal", "online", "app", "apps", "web", "site", "mail",
    "email", "my", "get",
    # Money and giveaways.
    "wallet", "exchange", "bonus", "promo", "giveaway", "rewards", "reward",
    "gift", "gifts", "free", "shop", "store",
)  # fmt: skip

#: Given names common enough that a single one, protected on its own, is
#: shared by many honest people. Lower-case, sorted.
FIRST_NAMES: tuple[str, ...] = (
    "aaron", "abdul", "abigail", "adam", "adrian", "ahmed", "aisha", "alan",
    "albert", "alejandro", "alex", "alexander", "alexandra", "alexei", "ali",
    "alice", "alicia", "alina", "amanda", "amelia", "amir", "amy", "ana",
    "anastasia", "andre", "andrea", "andrei", "andrew", "andy", "angel",
    "angela", "anita", "ann", "anna", "anne", "anthony", "anton", "antonio",
    "aria", "ariana", "arthur", "ashley", "austin", "ava", "barbara", "bella",
    "ben", "benjamin", "betty", "bill", "bob", "boris", "brandon", "brenda",
    "brian", "bruce", "bruno", "carl", "carla", "carlos", "carmen", "carol",
    "caroline", "catherine", "charles", "charlie", "charlotte", "chen",
    "chloe", "chris", "christian", "christina", "christine", "christopher",
    "claire", "clara", "claudia", "daniel", "daniela", "danny", "dave",
    "david", "deborah", "dennis", "diana", "diego", "dmitri", "dmitry",
    "donald", "donna", "dorothy", "dylan", "edward", "elena", "eli",
    "elizabeth", "ella", "emily", "emma", "eric", "erik", "eva", "evan",
    "evelyn", "fatima", "felix", "fernando", "francesca", "francisco",
    "frank", "gabriel", "gabriela", "gary", "george", "grace", "greg",
    "gregory", "hannah", "hans", "harry", "hassan", "helen", "henry",
    "hugo", "ian", "ibrahim", "igor", "irina", "isaac", "isabel",
    "isabella", "ivan", "jack", "jacob", "jake", "james", "jan", "jane",
    "janet", "jason", "javier", "jean", "jeff", "jennifer", "jenny",
    "jeremy", "jessica", "jim", "joan", "joe", "john", "johnny", "jon",
    "jonathan", "jordan", "jorge", "jose", "joseph", "josh", "joshua",
    "juan", "julia", "julian", "julie", "justin", "karen", "karl", "kate",
    "katherine", "kathy", "katie", "kevin", "kim", "kyle", "lara", "larry",
    "laura", "lauren", "lea", "lee", "lena", "leo", "leon", "liam", "lily",
    "linda", "lisa", "lucas", "lucia", "lucy", "luis", "luke", "luna",
    "maria", "marie", "mario", "mark", "marta", "martin", "mary", "mateo",
    "matt", "matthew", "max", "maya", "megan", "mei", "melissa", "mia",
    "michael", "michelle", "miguel", "mike", "mila", "mohamed", "mohammad",
    "mohammed", "monica", "muhammad", "nadia", "nancy", "natalia",
    "natalie", "natasha", "nathan", "nick", "nicole", "nikita", "nikolai",
    "nina", "noah", "nora", "oleg", "olga", "oliver", "olivia", "omar",
    "oscar", "pablo", "pamela", "patricia", "patrick", "paul", "paula",
    "pavel", "pedro", "peter", "philip", "rachel", "rafael", "raj", "ravi",
    "rebecca", "ricardo", "richard", "rita", "robert", "roberto", "robin",
    "roman", "ronald", "rosa", "rose", "ruth", "ryan", "sam", "samantha",
    "samuel", "sandra", "sara", "sarah", "scott", "sean", "sergei",
    "sergey", "sergio", "sharon", "simon", "sofia", "sophia", "sophie",
    "stephanie", "stephen", "steve", "steven", "susan", "tanya", "thomas",
    "tim", "tina", "tom", "tony", "tyler", "valentina", "vera", "victor",
    "victoria", "viktor", "vincent", "vladimir", "wei", "william", "yuki",
    "yusuf", "zoe",
)  # fmt: skip

_MODE_WHAT = {"name": "name", "username": "user name", "domain": "domain name"}


def _quoted(items: Iterable[str]) -> str:
    return ", ".join(f"“{i}”" for i in items)


def _code_points(chars: Iterable[str]) -> str:
    return ", ".join(f"U+{ord(c):04X}" for c in chars)


def _weak(plain: str, _letters: int) -> bool:
    weight = 0
    for c in plain:
        if is_letter(c):
            weight += 2 if _data.deciding_script(c) in ("Han", "Hangul", "Hiragana", "Katakana") else 1
    if weight <= 3:
        return True
    i = bisect_left(FIRST_NAMES, plain)
    return i < len(FIRST_NAMES) and FIRST_NAMES[i] == plain


def _entry_domain(text: str) -> Host | None:
    if not any(c in text for c in ".。．｡"):
        return None
    host = _host.parse(text)
    if host is None or host.registrable is None or not _host.known_suffix(host):
        return None
    return host


def _strip_handle(s: str) -> str:
    return s.strip().lstrip("@")


@dataclass(frozen=True)
class Detail:
    """What a check found, with a closeness score: the richer form of a
    ``Finding``.

    ``score`` says how close the candidate is to the protected entry, from
    0.0 to 1.0: a ranking aid for sorting a review queue, not a probability.
    Use ``confidence`` to decide what to act on.
    """

    #: The protected entry that was copied, exactly as given.
    protected: str
    #: What was checked: ``name``, ``username`` or ``domain``.
    label: str
    #: How close the candidate is to the entry, 0.0 to 1.0.
    score: float
    #: How sure the check is that this is a copy and not an honest name.
    confidence: Confidence
    #: Why, strongest evidence first. Codes are listed in ``REASON_CODES``.
    reasons: tuple[Reason, ...]

    def main_reason(self) -> str:
        """The code of the main reason: the first one."""
        return self.reasons[0].code if self.reasons else ""

    def to_finding(self) -> Finding:
        """The same result as a ``Finding``: kind LOOKALIKE, the label, the
        protected entry as the value, the confidence and the reasons."""
        return Finding(Kind.LOOKALIKE, self.label, self.protected, confidence=self.confidence, reasons=self.reasons)


class _Verdict:
    def __init__(self) -> None:
        self.reasons: list[tuple[str, str]] = []
        self.score = 1.0
        self.confidence = Confidence.LOW

    def add(self, code: str, factor: float, detail: str) -> None:
        self.reasons.append((code, detail))
        self.score *= factor

    def at_least(self, confidence: Confidence) -> None:
        if confidence > self.confidence:
            self.confidence = confidence


def _lookalike_ending(ending: str, protected: str) -> bool:
    if len(protected) < 3 or "." in protected or "." in ending:
        return False
    return prefix_distance(ending, protected, 1) == 1


def _tld_detail(ending: str, endings: list[str]) -> str:
    shown = ", ".join(f".{e}" for e in endings[:3])
    return f"The same name under a different ending: .{ending} in place of {shown}."


class Protected:
    """A list of names, user names and domains to protect, indexed once so
    that many candidates can be checked against it quickly.

    Give it everything other people must not pass for: your staff and
    admins, your brand, the employers on your job board, your own domains.
    Then ask, for any display name, user name or domain, whether it copies
    one of them with :meth:`check_name`, :meth:`check_username` and
    :meth:`check_domain`.

    An entry with a dot whose ending is in the Public Suffix List
    ("acme.com", "shop.acme.co.uk", "https://acme.com/about") is a domain:
    its registrable domain and every subdomain of it are never findings.
    Every other entry is a name.

    Empty entries and entries longer than 128 characters are skipped.
    Defaults: typos within one edit, :attr:`DEFAULT_AFFIXES`, no allow list,
    identical names not reported. The keyword arguments and the methods
    :meth:`max_typo_distance`, :meth:`affixes`, :meth:`allow` and
    :meth:`identical` set the same options; the methods return a new list.
    """

    #: The words looked for around a protected name unless ``affixes``
    #: replaces them.
    DEFAULT_AFFIXES: tuple[str, ...] = PROTECTED_AFFIXES

    def __init__(
        self,
        names: Iterable[str] = (),
        *,
        max_typo_distance: int = 1,
        affixes: Iterable[str] | None = None,
        allow: Iterable[str] = (),
        identical: bool = False,
    ) -> None:
        if isinstance(names, str):
            names = [names]
        self._entries: list[str] = []
        self._names = Index()
        self._labels = Index()
        self._endings: dict[int, list[str]] = {}
        self._domains: dict[str, int] = {}
        self._domain_depth = 0
        self._allowed: set[str] = set()
        self._allowed_domains: set[str] = set()
        self._affixes = Affixes(PROTECTED_AFFIXES if affixes is None else affixes)
        self._typos = max(0, min(int(max_typo_distance), 2))
        self._identical = bool(identical)
        for original in names:
            trimmed = _strip_handle(original)
            if not trimmed or len(trimmed) > MAX_CHARS:
                continue
            entry = len(self._entries)
            self._entries.append(original)
            self._names.add(trimmed, entry, _weak)
            host = _entry_domain(trimmed)
            if host is not None and host.registrable is not None:
                at = host.registrable
                registrable = host.join(at)
                label = host.labels[at]
                ending = host.suffix()
                self._domain_depth = max(self._domain_depth, registrable.count(".") + 1)
                self._domains.setdefault(_host.canonical(registrable), entry)
                self._labels.add(label, entry, _weak)
                item = self._labels.identical(casefold(label))
                if item is not None:
                    endings = self._endings.setdefault(item, [])
                    if ending not in endings:
                        endings.append(ending)
            else:
                self._labels.add(trimmed, entry, _weak)
        self._names.index_typos(self._typos)
        self._labels.index_typos(self._typos)
        self._add_allowed(allow if not isinstance(allow, str) else [allow])

    # --- options -----------------------------------------------------------

    def _copy(self) -> Protected:
        other = Protected.__new__(Protected)
        other.__dict__.update(self.__dict__)
        other._names = self._names.copy()
        other._labels = self._labels.copy()
        other._allowed = set(self._allowed)
        other._allowed_domains = set(self._allowed_domains)
        return other

    def max_typo_distance(self, edits: int) -> Protected:
        """A copy that counts this many edits as a typo: 0 turns typo
        matching off, 1 is the default, 2 is the most (larger values mean 2).
        Two edits apply only to entries of ten letters or more; entries below
        five letters and weak entries never get typo matching."""
        other = self._copy()
        other._typos = max(0, min(int(edits), 2))
        other._names.index_typos(other._typos)
        other._labels.index_typos(other._typos)
        return other

    def affixes(self, words: Iterable[str]) -> Protected:
        """A copy with these words in place of :attr:`DEFAULT_AFFIXES`: the
        words that, added to a protected name, still make a finding. An empty
        list turns added words off; digits around a name are always noticed."""
        other = self._copy()
        other._affixes = Affixes([words] if isinstance(words, str) else words)
        return other

    def allow(self, names: Iterable[str]) -> Protected:
        """A copy with names that are fine: a candidate equal to one of them
        (ignoring case and a leading "@") is never a finding, and neither is
        a domain on the allow list or any subdomain of it."""
        other = self._copy()
        other._add_allowed([names] if isinstance(names, str) else names)
        return other

    def _add_allowed(self, names: Iterable[str]) -> None:
        for name in names:
            trimmed = _strip_handle(name)
            if not trimmed or len(trimmed) > MAX_CHARS:
                continue
            self._allowed.add(casefold(trimmed))
            host = _entry_domain(trimmed)
            registrable = host.registrable_domain() if host is not None else None
            if registrable is not None:
                self._allowed_domains.add(_host.canonical(registrable))

    def identical(self, on: bool = True) -> Protected:
        """A copy that also reports a candidate equal to an entry, ignoring
        case and a leading "@". Turn it on for display names, where you
        already know the account is not the protected one; leave it off for
        user names, where the same handle is the same account."""
        other = self._copy()
        other._identical = bool(on)
        return other

    def __len__(self) -> int:
        return len(self._entries)

    def is_empty(self) -> bool:
        """True when the list has no entries; every check then returns None."""
        return not self._entries

    def __repr__(self) -> str:
        return f"Protected({self._entries!r})"

    # --- checks ------------------------------------------------------------

    def check_name(self, candidate: str) -> Finding | None:
        """Does this display name copy a protected entry? The finding has
        label ``name`` and the protected entry as its value, or None."""
        detail = self.name_detail(candidate)
        return None if detail is None else detail.to_finding()

    def name_detail(self, candidate: str) -> Detail | None:
        """:meth:`check_name` with the closeness score."""
        return self._person(candidate, "name")

    def check_username(self, candidate: str) -> Finding | None:
        """Does this user name (handle) copy a protected entry? A leading "@"
        is ignored. The finding has label ``username``, or None."""
        detail = self.username_detail(candidate)
        return None if detail is None else detail.to_finding()

    def username_detail(self, candidate: str) -> Detail | None:
        """:meth:`check_username` with the closeness score."""
        return self._person(candidate, "username")

    def check_domain(self, candidate: str) -> Finding | None:
        """Does this domain copy a protected entry? Takes a host name or a
        URL; compares by registrable domain. A protected domain itself and
        its subdomains are never findings. The finding has label ``domain``,
        or None, also when the input holds no domain name."""
        detail = self.domain_detail(candidate)
        return None if detail is None else detail.to_finding()

    def domain_detail(self, candidate: str) -> Detail | None:
        """:meth:`check_domain` with the closeness score."""
        if not isinstance(candidate, str):
            return None
        host = _host.parse(candidate)
        if host is None or host.registrable is None:
            return None
        at = host.registrable
        registrable = _host.canonical(host.join(at))
        if registrable in self._domains or registrable in self._allowed_domains:
            return None
        parent = host.join(at)

        # A protected domain before the "@" of a URL that goes elsewhere.
        user = _host.userinfo_host(candidate)
        shown = user.registrable_domain() if user is not None else None
        if shown is not None:
            shown = _host.canonical(shown)
            if shown in self._domains:
                verdict = _Verdict()
                verdict.add(
                    "brand_in_userinfo",
                    0.80,
                    f"The protected domain {shown} is written before the “@” of a link that goes to {parent}.",
                )
                verdict.at_least(Confidence.HIGH)
                return self._detail(self._domains[shown], "domain", verdict)

        # A protected domain, whole, among the subdomains.
        for end in range(at, 0, -1):
            for count in range(2, min(self._domain_depth, end) + 1):
                run = _host.canonical(".".join(host.labels[end - count : end]))
                if run in self._domains:
                    verdict = _Verdict()
                    verdict.add("brand_in_subdomain", 0.80, f"The protected domain {run} is used as a subdomain of {parent}.")
                    verdict.at_least(Confidence.HIGH)
                    self._punycode(host, verdict)
                    return self._detail(self._domains[run], "domain", verdict)

        label = host.written[at]
        if len(label) <= MAX_CHARS:
            hit = self._labels.search(label, self._affixes, 0)
            if hit is not None:
                return self._label_detail(host, label, hit, False)
            # The protected name as one hyphen-separated part.
            parts = label.split("-")
            if 2 <= len(parts) <= 8:
                none = Affixes()
                for part in parts:
                    phit = self._labels.search(part, none, 0)
                    if phit is not None and (
                        not self._labels.item(phit.item).weak or phit.kind is not HitKind.IDENTICAL
                    ):
                        detail = self._label_detail(host, part, phit, True)
                        if detail is not None:
                            return detail
            hit = self._labels.search(label, self._affixes, self._typos)
            if hit is not None:
                return self._label_detail(host, label, hit, False)

        # The protected name alone, or a look-alike of it, as a subdomain.
        none = Affixes()
        for sub in list(reversed(host.written[:at]))[:8]:
            chars = sub[:MAX_CHARS]
            shit = self._labels.search(chars, none, 0)
            if shit is None:
                continue
            item = self._labels.item(shit.item)
            verdict = _Verdict()
            if shit.kind is HitKind.EXACT:
                facts = explain(self._labels, shit, chars, none)
                facts.seps = None
                facts.edge = []
                self._judge("domain", facts, item.weak, item.letters, verdict)
                if not verdict.reasons:
                    continue
            elif shit.kind is not HitKind.IDENTICAL:
                continue
            verdict.add(
                "brand_in_subdomain",
                0.60,
                f"The protected name “{item.text}” is used as a subdomain of {parent}.",
            )
            self._punycode(host, verdict)
            return self._detail(item.entry, "domain", verdict)
        return None

    def _label_detail(self, host: Host, chars: str, hit: Hit, part: bool) -> Detail | None:
        item = self._labels.item(hit.item)
        endings = self._endings.get(hit.item, [])
        ending = host.suffix()
        name = item.text
        verdict = _Verdict()
        strong = not item.weak

        if hit.kind is HitKind.IDENTICAL and not part:
            if not endings:
                return None
            extended = any(ending.startswith(e) and ending[len(e) :].startswith(".") for e in endings)
            if host.private_suffix and not extended:
                verdict.add(
                    "brand_in_subdomain",
                    0.60,
                    f"The protected name “{name}” is registered under the shared domain {ending}.",
                )
            else:
                verdict.add("tld_swap", 0.85, _tld_detail(ending, endings))
                if any(_lookalike_ending(ending, e) for e in endings):
                    verdict.at_least(Confidence.MEDIUM)
            self._punycode(host, verdict)
            return self._detail(item.entry, "domain", verdict)

        facts = explain(self._labels, hit, chars, self._affixes)
        if hit.kind is HitKind.EXACT and not endings and facts.only_separators() and not part:
            return None  # "pavel-durov.com" for the name "Pavel Durov"
        words = facts.words
        facts.words = []
        if part:
            facts.seps = None
            facts.edge = []
        self._judge("domain", facts, item.weak, item.letters, verdict)
        if part:
            verdict.add(
                "combined_domain",
                0.60,
                f"The protected name “{name}” is combined with other words in a different domain.",
            )
        elif words:
            plural = "word" if len(words) == 1 else "words"
            verdict.add(
                "combined_domain",
                0.70,
                f"The protected name “{name}” is combined with the {plural} {_quoted(words)} in a different domain.",
            )
            if strong:
                verdict.at_least(Confidence.MEDIUM)
        if facts.edit is not None:
            slip = facts.edit.how in ("doubled", "undoubled", "swapped")
            if slip and item.letters >= 8:
                verdict.at_least(Confidence.MEDIUM)
        same_ending = ending in endings
        if endings and not same_ending and hit.kind is not HitKind.AFFIX and not part:
            verdict.add("tld_swap", 0.85, _tld_detail(ending, endings))
        if not verdict.reasons:
            return None
        self._punycode(host, verdict)
        return self._detail(item.entry, "domain", verdict)

    def _punycode(self, host: Host, verdict: _Verdict) -> None:
        if not host.idn:
            return
        ascii_form = host.ascii()
        if ascii_form is not None:
            verdict.add(
                "punycode",
                1.0,
                f"Internationalized domain name: it reads as {host.join(0)} and is encoded as {ascii_form}.",
            )

    def _person(self, candidate: str, mode: str) -> Detail | None:
        if not isinstance(candidate, str):
            return None
        chars = _strip_handle(candidate)[:MAX_CHARS]
        if not chars:
            return None
        if casefold(chars) in self._allowed:
            return None
        hit = self._names.search(chars, self._affixes, self._typos)
        if hit is None:
            return None
        item = self._names.item(hit.item)
        what = _MODE_WHAT[mode]
        verdict = _Verdict()
        if hit.kind is HitKind.IDENTICAL:
            if not self._identical:
                return None
            verdict.add("identical", 1.0, f"The same {what} as the protected one, ignoring case.")
            verdict.at_least(Confidence.MEDIUM)
            return self._detail(item.entry, mode, verdict)
        facts = explain(self._names, hit, chars, self._affixes)
        self._judge(mode, facts, item.weak, item.letters, verdict)
        if facts.words:
            plural = "word" if len(facts.words) == 1 else "words"
            verdict.add("added_word", 0.75, f"The {plural} {_quoted(facts.words)} added to the protected {what}.")
            # "teammate" is not "mate" with a word added.
            if not item.weak and (item.letters >= 5 or not facts.glued):
                verdict.at_least(Confidence.MEDIUM)
        if not verdict.reasons:
            found = hidden(chars)
            if not found:
                verdict.add("separators", 0.90, f"Written differently around the protected {what}.")
            else:
                verdict.add("invisible_characters", 0.98, f"Invisible characters around the {what}: {_code_points(found)}.")
        return self._detail(item.entry, mode, verdict)

    def _judge(self, mode: str, facts: Facts, weak: bool, letters: int, verdict: _Verdict) -> None:
        strong = not weak
        what = _MODE_WHAT[mode]
        domain = mode == "domain"
        same_name = Confidence.MEDIUM if self._identical else Confidence.LOW

        def listed(*classes: SwapClass) -> str | None:
            items = [f"{describe(s.cand)} in place of {describe(s.prot)}" for s in facts.swaps if s.cls in classes]
            if not items:
                return None
            shown = ", ".join(items[:4])
            if len(items) <= 4:
                return shown
            return f"{shown} and {len(items) - 4} more"

        items = listed(SwapClass.CONFUSABLE)
        if items is not None:
            verdict.add("confusable_characters", 0.95, f"Look-alike characters: {items}.")
            verdict.at_least(Confidence.HIGH if strong else Confidence.MEDIUM)
        if facts.invisible:
            verdict.add(
                "invisible_characters", 0.98, f"Invisible characters inside the {what}: {_code_points(facts.invisible)}."
            )
            verdict.at_least(Confidence.HIGH if strong else Confidence.MEDIUM)
        items = listed(SwapClass.DIGIT)
        if items is not None:
            verdict.add("digit_substitution", 0.88, f"Digits in place of letters: {items}.")
            if strong:
                verdict.at_least(Confidence.HIGH)
            elif domain:
                verdict.at_least(Confidence.MEDIUM)
        items = listed(SwapClass.ASCII_ONE, SwapClass.ASCII_PAIR)
        if items is not None:
            verdict.add("ascii_lookalike", 0.92, f"Letters that read alike: {items}.")
            sure = any(
                s.cls is SwapClass.ASCII_ONE or (s.cls is SwapClass.ASCII_PAIR and letters >= s.min_letters)
                for s in facts.swaps
            )
            if sure and strong:
                verdict.at_least(Confidence.HIGH)
            elif sure and domain:
                verdict.at_least(Confidence.MEDIUM)
        if facts.edit is not None:
            edit = facts.edit

            def q(c: str) -> str:
                return f"“{c}”"

            if edit.how == "two":
                edits, detail = 2.0, f"Two edits away from the protected {what}."
            else:
                how = {
                    "swapped": lambda: f"{q(edit.a)} and {q(edit.b)} are swapped",
                    "doubled": lambda: f"{q(edit.a)} is doubled",
                    "undoubled": lambda: f"the doubled {q(edit.a)} is written once",
                    "dropped": lambda: f"{q(edit.a)} is left out",
                    "added": lambda: f"{q(edit.a)} is added",
                    "replaced": lambda: f"{q(edit.b)} is written in place of {q(edit.a)}",
                }[edit.how]()
                edits, detail = 1.0, f"One edit away from the protected {what}: {how}."
            factor = 0.9 * max(0.0, 1.0 - edits / max(letters, 1))
            verdict.add("typo", factor, detail)
        items = listed(SwapClass.ACCENT)
        if items is not None:
            verdict.add("accent_marks", 0.92, f"Accent marks added or removed: {items}.")
            if mode == "name":
                verdict.at_least(same_name)
            elif strong:
                verdict.at_least(Confidence.MEDIUM)
        items = listed(SwapClass.VARIANT)
        if items is not None:
            verdict.add("letter_variant", 0.92, f"Another way to write the same letter: {items}.")
            if mode == "name":
                verdict.at_least(same_name)
            elif mode == "username":
                if strong:
                    verdict.at_least(Confidence.MEDIUM)
            elif strong:
                verdict.at_least(Confidence.HIGH)
            else:
                verdict.at_least(Confidence.MEDIUM)
        seps = facts.seps
        if seps is not None and seps.how == "added":
            verdict.add("separators", 0.90, f"Separators added inside the {what}: {_quoted(seps.added[:3])}.")
            if strong and (domain or seps.count >= 3):
                verdict.at_least(Confidence.MEDIUM)
            elif mode == "name":
                verdict.at_least(same_name)
        elif seps is not None:
            how = "removed from" if seps.how == "removed" else "moved or changed inside"
            verdict.add("separators", 0.90, f"Separators {how} the {what}.")
            spelled_out = seps.how == "changed" and seps.count >= 3
            if strong and spelled_out:
                verdict.at_least(Confidence.MEDIUM)
            elif mode == "name":
                verdict.at_least(same_name)
            elif domain and strong:
                verdict.at_least(Confidence.MEDIUM)
        elif facts.edge:
            verdict.add("separators", 0.90, f"Characters added around the {what}: {_quoted(facts.edge[:3])}.")
        if facts.digits:
            verdict.add("added_digits", 0.85, f"Digits “{facts.digits}” added to the protected {what}.")
        if facts.scripts:
            verdict.add("mixed_script", 1.0, f"Letters of different scripts in one {what}: {', '.join(facts.scripts)}.")
        # A typo is never the strongest kind of evidence.
        if facts.edit is not None and verdict.confidence > Confidence.MEDIUM:
            verdict.confidence = Confidence.MEDIUM

    def _detail(self, entry: int, mode: str, verdict: _Verdict) -> Detail | None:
        if not 0 <= entry < len(self._entries):
            return None
        ordered = sorted(verdict.reasons, key=lambda r: _ORDER[r[0]])
        return Detail(
            protected=self._entries[entry],
            label=mode,
            score=min(1.0, max(0.0, verdict.score)),
            confidence=verdict.confidence,
            reasons=tuple(Reason(code, detail) for code, detail in ordered),
        )


def registrable_domain(host_or_url: str) -> str | None:
    """The registrable domain of a host name or URL: the public suffix plus
    one label, the part someone registers. Lower-case, with punycode decoded.

    Uses the bundled Public Suffix List (``PUBLIC_SUFFIX_LIST_VERSION``),
    wildcard and exception rules and the private section included. None when
    the input holds no domain name, or is a public suffix itself. Reads at
    most the first 4,096 characters."""
    if not isinstance(host_or_url, str):
        return None
    host = _host.parse(host_or_url)
    return None if host is None else host.registrable_domain()


def public_suffix_list_version() -> str:
    return _data.public_suffixes()[0]
