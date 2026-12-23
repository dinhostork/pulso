"""Label Perspectives with the key terms their members share (#95).

Pure and deterministic: the same groups and bodies give the same labels in
any input order. A label is a list of words people used, never a sentence,
and never the wording of a single person: a term must appear in at least two
member Opinions. See docs/architecture/opinion-engine.md, "Labels and
representatives".

Tokenization and the stop list are English only (decision D-7).
"""

import math
import re
import unicodedata
from collections import Counter
from collections.abc import Collection, Mapping, Sequence
from itertools import pairwise
from typing import Protocol

MIN_TERMS = 2
MAX_LABEL_TERMS = 4
MIN_TERM_MEMBERS = 2
MIN_TERM_LETTERS = 3
MAX_TERM_CHARS = 40

# Function words, contractions typed without their apostrophe, URL parts, and
# words so general that they fit any argument. Changing this list, or any rule
# below, changes labels: give `KeyTermLabeler.key` a new version.
STOP_WORDS = frozenset(
    """
    a about above after again against all almost also although always am an and another any
    anyone anything are as at away back be because been before being below between both but by
    can cannot cant com could did didnt do does doesnt doing done dont down during each either
    else enough even ever every everyone everything few for from further get gets getting go goes
    going had has have having he her here hers herself him himself his how http https i if im in
    into is isnt it its itself ive just keep keeps less let like made make makes many may me might
    mine more most much must my myself need never no nobody nor not nothing now of off often on
    once one only or other our ours out over own per put rather really same say see she should
    since so some someone something still such take takes than that thats the their theirs them
    themselves then there these they thing things think this those through to too under until up us
    very want was way we well were what when where which while who whole whom whose why will with
    without wont would www yes yet you your yours yourself
    """.split()
)

_WORD = re.compile(r"[^\W_]+(?:['\u2019][^\W_]+)*")
_APOSTROPHE = re.compile(r"['\u2019]")
_CLITICS = frozenset({"s", "d", "ll", "m", "re", "ve"})
# Between two words of one phrase: spaces, or the hyphen of a compound.
_PHRASE_GAP = re.compile(r"[^\S\n]+|-")


class PerspectiveLabeler(Protocol):
    """Gives each Perspective of one Story its system label."""

    @property
    def key(self) -> str:
        """Identity of the algorithm and its rules; it enters the input signature."""

    def label(
        self, perspectives: Sequence[Collection[int]], bodies: Mapping[int, str]
    ) -> tuple[tuple[str, ...], ...]:
        """One label per Perspective, in order; an empty tuple means no label.

        `perspectives` holds the member Opinion IDs of each Perspective and
        `bodies` the text of every eligible Opinion of the Story.
        """


def _tokens(word: str) -> list[str | None]:
    """The tokens of one lowercase word; None is a word that cannot be in a term."""

    parts = _APOSTROPHE.split(word)
    if parts[-1] == "t":  # don't, isn't, won't
        return [None]
    if len(parts) > 1 and parts[-1] in _CLITICS:  # council's, they'll
        parts.pop()
    return [None if part in STOP_WORDS else part for part in parts]


def opinion_terms(body: str) -> frozenset[str]:
    """The unigrams and bigrams of one Opinion that may enter a label.

    A bigram joins two neighbouring words of one phrase: never across
    punctuation, a line break or a stop word.
    """

    text = unicodedata.normalize("NFC", body.lower())
    tokens: list[str | None] = []
    end = 0
    for match in _WORD.finditer(text):
        if not _PHRASE_GAP.fullmatch(text, end, match.start()):
            tokens.append(None)
        tokens.extend(_tokens(match.group()))
        end = match.end()
    unigrams = {token for token in tokens if token is not None}
    bigrams = {f"{a} {b}" for a, b in pairwise(tokens) if a is not None and b is not None}
    return frozenset(term for term in unigrams | bigrams if _is_presentable(term))


def _is_presentable(term: str) -> bool:
    letters = sum(char.isalpha() for char in term)
    return letters >= MIN_TERM_LETTERS and len(term) <= MAX_TERM_CHARS


def _without_redundancy(ranked: Sequence[str], members: Mapping[str, int]) -> list[str]:
    """Drop terms that repeat another one, keeping the ranking.

    A word is dropped when a bigram holding it is shared by as many members:
    "wind farm" says all that "wind" and "farm" say. Of any other pair where
    one term contains the other, the better ranked one stays.
    """

    covered = {
        word
        for term in ranked
        if " " in term
        for word in term.split()
        if members[word] <= members[term]
    }
    kept: list[str] = []
    for term in ranked:
        words = set(term.split())
        if term in covered or any(
            words <= set(other.split()) or words >= set(other.split()) for other in kept
        ):
            continue
        kept.append(term)
    return kept


class KeyTermLabeler:
    """Class-based TF-IDF: terms common in a Perspective and uncommon in its Story.

    Each Perspective is a class and `average` is the mean number of terms per
    class. A term scores `share of the Perspective * log(1 + average / uses in
    the Story)`. An Opinion counts a term once, so repeating a word does not
    push it into a label.
    """

    key = "keyterms:ctfidf@1"

    def label(
        self, perspectives: Sequence[Collection[int]], bodies: Mapping[int, str]
    ) -> tuple[tuple[str, ...], ...]:
        if not perspectives:
            return ()
        terms = {opinion_id: opinion_terms(body) for opinion_id, body in bodies.items()}
        story = Counter(term for found in terms.values() for term in found)
        average = story.total() / len(perspectives)
        return tuple(
            self._label(
                Counter(term for member in members for term in terms[member]), story, average
            )
            for members in map(frozenset, perspectives)
        )

    def _label(self, members: Counter[str], story: Counter[str], average: float) -> tuple[str, ...]:
        # The Perspective's own size divides every score alike, so it is left out.
        scores = {
            term: count * math.log1p(average / story[term])
            for term, count in members.items()
            if count >= MIN_TERM_MEMBERS
        }
        ranked = sorted(scores, key=lambda term: (-scores[term], term))
        kept = _without_redundancy(ranked, members)[:MAX_LABEL_TERMS]
        return tuple(kept) if len(kept) >= MIN_TERMS else ()
