"""Semantic fallback tagger: nearest exemplar by character-trigram cosine similarity.

It runs only when the regex patterns found nothing, so it can add recall but never remove
a regex tag. A turn gets the label of its most similar exemplar only if that similarity is
at least `threshold` and beats the most similar NEUTRAL exemplar by at least `margin`.
Standard library only; an inverted index keeps the cost to the trigrams in the turn.
"""

from collections import Counter, defaultdict
from math import sqrt

from .rules import A_GUARANTEE, A_HUMAN_CLAIM, A_SALES, A_SENSITIVE, C_BOT_QUESTION, C_OPTOUT, PHRASE_RULE_BITS

NEUTRAL = 0


def _trigrams(text: str) -> Counter:
    padded = f"  {text.lower()}  "
    return Counter(padded[i:i + 3] for i in range(len(padded) - 2))


class _Index:
    def __init__(self, labelled: list[tuple[int, str]]):
        self.labels = []
        self.postings: dict[str, list[tuple[int, float]]] = defaultdict(list)
        for i, (label, text) in enumerate(labelled):
            grams = _trigrams(text)
            norm = sqrt(sum(c * c for c in grams.values()))
            self.labels.append(label)
            for gram, count in grams.items():
                self.postings[gram].append((i, count / norm))

    def best(self, text: str) -> tuple[int, float, float]:
        """Return (best label, its similarity, best NEUTRAL similarity)."""
        grams = _trigrams(text)
        norm = sqrt(sum(c * c for c in grams.values())) or 1.0
        scores: dict[int, float] = defaultdict(float)
        for gram, count in grams.items():
            weight = count / norm
            for i, w in self.postings.get(gram, ()):
                scores[i] += weight * w
        best_label, best_sim, neutral_sim = NEUTRAL, 0.0, 0.0
        for i, sim in scores.items():
            label = self.labels[i]
            if label == NEUTRAL:
                neutral_sim = max(neutral_sim, sim)
            elif sim > best_sim:
                best_label, best_sim = label, sim
        return best_label, best_sim, neutral_sim


class SemanticTagger:
    def __init__(self, config: dict):
        self.threshold = float(config["threshold"])
        self.margin = float(config["margin"])
        agent_bits = {"SALES": A_SALES, "GUARANTEE": A_GUARANTEE, "HUMAN_CLAIM": A_HUMAN_CLAIM,
                      "SENSITIVE": A_SENSITIVE, "NEUTRAL": NEUTRAL, **PHRASE_RULE_BITS}
        customer_bits = {"OPTOUT": C_OPTOUT, "BOT_QUESTION": C_BOT_QUESTION, "NEUTRAL": NEUTRAL}
        exemplars = config["exemplars"]
        self._agent = _Index([(agent_bits[name], text) for name, texts in exemplars["agent"].items()
                              if name in agent_bits for text in texts])
        self._customer = _Index([(customer_bits[name], text) for name, texts in exemplars["customer"].items()
                                 for text in texts])

    def tag(self, text: str, speaker: str) -> int:
        index = self._agent if speaker == "agent" else self._customer
        label, sim, neutral_sim = index.best(text)
        if label != NEUTRAL and sim >= self.threshold and sim - neutral_sim >= self.margin:
            return label
        return 0
