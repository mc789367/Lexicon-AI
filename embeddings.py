"""Local GloVe vectors and cosine similarity.

The asset is data/glove_6B_50d_common.txt, a filtered slice of the
pretrained GloVe 6B 50-dimensional vectors (Wikipedia 2014 + Gigaword).
Rebuild it with scripts/prepare_embeddings.py. Vectors stay on disk.
They are not stored in MongoDB.
"""

from pathlib import Path

import numpy as np

DEFAULT_PATH = Path(__file__).resolve().parent / "data" / "glove_6B_50d_common.txt"
DIMENSIONS = 50

# Random word pairs in this model cluster well below related pairs.
# These percentiles are ranks in that distribution, not probabilities.
WARM_PERCENTILE = 72
HOT_PERCENTILE = 93

# A useful beacon is related, but not a near-synonym of the target.
BEACON_MIN_SIMILARITY = 0.45
BEACON_MAX_SIMILARITY = 0.70
BEACON_WIDE_MIN_SIMILARITY = 0.28
BEACON_WIDE_MAX_SIMILARITY = 0.78

_CACHE = {}


def spelling_overlap(left, right):
    """True when two words share a long prefix, as in glacier/glacial."""
    if len(left) < 4 or len(right) < 4:
        return False
    return left[:4] == right[:4]


def cosine_similarity(left, right):
    """Cosine similarity of two vectors. This is not a probability."""
    left = np.asarray(left, dtype=np.float64)
    right = np.asarray(right, dtype=np.float64)
    denominator = np.linalg.norm(left) * np.linalg.norm(right)
    if denominator == 0:
        return 0.0
    return float(np.dot(left, right) / denominator)


def calibrate_thresholds(normalized, warm_percentile=WARM_PERCENTILE, hot_percentile=HOT_PERCENTILE):
    """Set Cold/Warm/Hot cutoffs from pairwise cosine values in this vocabulary."""
    count = len(normalized)
    if count < 2:
        return 0.35, 0.55
    rng = np.random.default_rng(0)
    sample = min(2500, count * (count - 1))
    left = rng.integers(0, count, size=sample)
    right = rng.integers(0, count, size=sample)
    right = np.where(left == right, (right + 1) % count, right)
    similarities = np.sum(normalized[left] * normalized[right], axis=1)
    warm_at = float(np.percentile(similarities, warm_percentile))
    hot_at = float(np.percentile(similarities, hot_percentile))
    if hot_at < warm_at + 0.02:
        hot_at = warm_at + 0.02
    return warm_at, hot_at


class EmbeddingIndex:
    def __init__(self, words, matrix, warm_at, hot_at):
        self.words = tuple(words)
        self.index = {word: position for position, word in enumerate(self.words)}
        self.matrix = np.asarray(matrix, dtype=np.float64)
        if self.matrix.ndim != 2 or self.matrix.shape[0] != len(self.words):
            raise ValueError("Embedding matrix does not match the word list.")
        norms = np.linalg.norm(self.matrix, axis=1)
        safe = norms.copy()
        safe[safe == 0] = 1.0
        self.normalized = self.matrix / safe[:, None]
        self.warm_at = float(warm_at)
        self.hot_at = float(hot_at)
        self.dimension = int(self.matrix.shape[1])

    @classmethod
    def from_vectors(cls, mapping, warm_at, hot_at):
        words = list(mapping)
        matrix = np.vstack([np.asarray(mapping[word], dtype=np.float64) for word in words])
        return cls(words, matrix, warm_at, hot_at)

    def contains(self, word):
        return word in self.index

    def similarity(self, left, right):
        return float(np.dot(self.normalized[self.index[left]], self.normalized[self.index[right]]))

    def temperature(self, similarity):
        if similarity >= self.hot_at:
            return "hot"
        if similarity >= self.warm_at:
            return "warm"
        return "cold"

    def choose_beacon(self, target, rng):
        """Pick a related vocabulary word that is not the target."""
        vector = self.normalized[self.index[target]]
        similarities = self.normalized @ vector
        candidates = []
        for word, position in self.index.items():
            if word == target:
                continue
            candidates.append((word, float(similarities[position])))
        if not candidates:
            raise ValueError(f"No beacon available for {target}.")

        def pool(low, high, skip_related_spelling):
            found = []
            for word, similarity in candidates:
                if skip_related_spelling and spelling_overlap(target, word):
                    continue
                if low <= similarity <= high:
                    found.append((word, similarity))
            return found

        chosen = (
            pool(BEACON_MIN_SIMILARITY, BEACON_MAX_SIMILARITY, True)
            or pool(BEACON_WIDE_MIN_SIMILARITY, BEACON_WIDE_MAX_SIMILARITY, True)
            or pool(-1.0, 0.85, True)
            or candidates
        )
        word, similarity = rng.choice(sorted(chosen, key=lambda item: item[0]))
        return word, float(similarity)


def _read_embeddings(path):
    words = []
    rows = []
    seen = set()
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            parts = line.rstrip().split(" ")
            if len(parts) != DIMENSIONS + 1:
                continue
            word = parts[0].lower()
            if not word.isalpha() or word in seen:
                continue
            try:
                rows.append([float(value) for value in parts[1:]])
            except ValueError:
                continue
            seen.add(word)
            words.append(word)
    if not words:
        raise ValueError(f"No vectors found in {path}.")
    matrix = np.asarray(rows, dtype=np.float64)
    norms = np.linalg.norm(matrix, axis=1)
    safe = norms.copy()
    safe[safe == 0] = 1.0
    normalized = matrix / safe[:, None]
    warm_at, hot_at = calibrate_thresholds(normalized)
    return EmbeddingIndex(words, matrix, warm_at, hot_at)


def load_embeddings(path=None):
    path = Path(path) if path is not None else DEFAULT_PATH
    if not path.exists():
        raise FileNotFoundError(
            f"Missing {path}. Prepare it with scripts/prepare_embeddings.py "
            "from glove.6B.50d.txt."
        )
    key = (str(path.resolve()), path.stat().st_mtime_ns)
    cached = _CACHE.get(key)
    if cached is None:
        _CACHE.clear()
        cached = _read_embeddings(path)
        _CACHE[key] = cached
    return cached
