"""Vector Voyager rules, separate from the Streamlit screen."""

import random
import secrets

from categories import CATEGORIES

MAX_GUESSES = 20
MAX_HINTS = 3
HINT_PENALTY = 10
WIN_BASE = 1000
GUESS_BONUS = 40
LOSS_SCALE = 400
TREND_EPSILON = 0.01
HINT_DIFFICULTIES = ("Difficult", "Medium", "Easy")

TEMPERATURE_LABELS = {"cold": "Cold", "warm": "Warm", "hot": "Hot"}
TREND_LABELS = {
    "warmer": "Getting warmer",
    "colder": "Colder",
    "steady": "About the same",
}


def normalize_word(raw):
    if raw is None:
        return ""
    return raw.strip().lower()


def calculate_score(status, guess_similarities, guesses_left, hints_used=0):
    """Score a finished game.

    A win is 1000 points plus 40 for each guess still unused, minus 10
    points for each successfully generated hint.
    A loss scores 400 times the best player cosine, rounded, and never
    treats that cosine as a probability. Surrender scores 0.
    The starting beacon is not a guess and is not part of this score.
    """
    if status == "surrendered":
        return 0
    if status == "won":
        return WIN_BASE + guesses_left * GUESS_BONUS - hints_used * HINT_PENALTY
    if status == "lost":
        best = max(guess_similarities, default=0.0)
        return int(round(max(0.0, best) * LOSS_SCALE))
    raise ValueError(f"Cannot score status {status}.")


def _trend(delta):
    if delta > TREND_EPSILON:
        return "warmer"
    if delta < -TREND_EPSILON:
        return "colder"
    return "steady"


class Game:
    def __init__(
        self,
        category,
        target,
        beacon,
        beacon_similarity,
        warm_at,
        hot_at,
        game_id=None,
    ):
        self.category = category
        self.target = target
        self.beacon = beacon
        self.beacon_similarity = float(beacon_similarity)
        self.warm_at = float(warm_at)
        self.hot_at = float(hot_at)
        self.game_id = game_id or secrets.token_hex(8)
        self.guesses_left = MAX_GUESSES
        self.history = []
        self.hints = []
        self.status = "playing"
        self.score = None
        self.saved = False
        self.message = None

    @classmethod
    def new(cls, category, embeddings, rng=None, words=None):
        if category not in CATEGORIES:
            raise ValueError(f"Unknown category {category}.")
        chooser = rng if rng is not None else random
        source = words if words is not None else CATEGORIES[category]["words"]
        available = [word for word in source if embeddings.contains(word)]
        if not available:
            raise ValueError(f"No embedded words available for {category}.")
        target = chooser.choice(tuple(available))
        beacon, beacon_similarity = embeddings.choose_beacon(target, chooser)
        return cls(
            category,
            target,
            beacon,
            beacon_similarity,
            embeddings.warm_at,
            embeddings.hot_at,
            game_id=None,
        )

    def temperature(self, similarity):
        if similarity >= self.hot_at:
            return "hot"
        if similarity >= self.warm_at:
            return "warm"
        return "cold"

    def best_guess(self):
        if not self.history:
            return None
        return max(self.history, key=lambda item: (item["similarity"], -item["number"]))

    @property
    def hints_used(self):
        return len(self.hints)

    @property
    def hint_penalty(self):
        return self.hints_used * HINT_PENALTY

    def add_hint(self, clue):
        if self.status != "playing":
            raise ValueError("Hints are unavailable after the game ends.")
        if self.hints_used >= MAX_HINTS:
            raise ValueError("You have used all available hints.")
        normalized = " ".join(clue.casefold().split())
        if any(" ".join(item["text"].casefold().split()) == normalized for item in self.hints):
            raise ValueError("The hint repeats an earlier clue.")
        self.hints.append(
            {"difficulty": HINT_DIFFICULTIES[self.hints_used], "text": clue}
        )

    def ordered_history(self, view):
        if view == "chronological":
            return list(self.history)
        return sorted(self.history, key=lambda item: (-item["similarity"], item["number"]))

    def guess(self, raw, embeddings):
        if self.status != "playing":
            self.message = ("over", "The game is over.")
            return self.message

        word = normalize_word(raw)
        if not word or not word.isascii() or not word.isalpha():
            self.message = ("invalid", "Enter a single English word.")
            return self.message
        if not embeddings.contains(word):
            self.message = ("unsupported", "That word is not in the embedding vocabulary.")
            return self.message
        if any(item["word"] == word for item in self.history):
            self.message = ("repeat", f"You already guessed {word}.")
            return self.message

        similarity = embeddings.similarity(word, self.target)
        reference = self.beacon_similarity if not self.history else self.history[-1]["similarity"]
        delta = similarity - reference
        trend = _trend(delta)
        entry = {
            "number": len(self.history) + 1,
            "word": word,
            "similarity": similarity,
            "temperature": self.temperature(similarity),
            "delta": delta,
            "trend": trend,
        }
        self.history.append(entry)
        self.guesses_left -= 1

        if word == self.target:
            self._finish("won")
            self.message = ("win", f"Correct. The hidden word is {self.target}.")
            return self.message
        if self.guesses_left == 0:
            self._finish("lost")
            self.message = ("loss", f"Out of guesses. The word was {self.target}.")
            return self.message
        label = TEMPERATURE_LABELS[entry["temperature"]]
        self.message = (
            "guess",
            f"{word} · cosine {similarity:.3f} · {label} · {TREND_LABELS[trend]}",
        )
        return self.message

    def surrender(self):
        if self.status != "playing":
            self.message = ("over", "The game is over.")
            return self.message
        self._finish("surrendered")
        self.message = ("surrender", f"You surrendered. The word was {self.target}.")
        return self.message

    def _finish(self, status):
        self.status = status
        self.score = calculate_score(
            status,
            [item["similarity"] for item in self.history],
            self.guesses_left,
            self.hints_used,
        )

    def score_parts(self):
        if self.status == "won":
            bonus = self.guesses_left * GUESS_BONUS
            parts = [
                ("Exact match", WIN_BASE),
                ("Guesses remaining", bonus),
            ]
            if self.hint_penalty:
                parts.append(("AI hint penalty", -self.hint_penalty))
            return parts
        if self.status == "lost":
            best = self.best_guess()
            return [
                ("Closest cosine similarity", best["similarity"]),
                ("Points", self.score),
            ]
        if self.status == "surrendered":
            return [("Surrender", 0)]
        return []

    def to_score_record(self):
        best = self.best_guess()
        return {
            "game_id": self.game_id,
            "category": self.category,
            "target": self.target,
            "outcome": self.status,
            "score": self.score,
            "guesses_used": len(self.history),
            "best_similarity": None if best is None else best["similarity"],
            "best_word": None if best is None else best["word"],
        }
