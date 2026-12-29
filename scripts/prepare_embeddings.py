"""Build the local embedding asset from GloVe 6B 50-dimensional vectors.

The game never downloads vectors. Run this once when preparing the asset:

    python scripts/prepare_embeddings.py

Accepted input (pick one):

- glove.6B.50d.txt from https://nlp.stanford.edu/data/glove.6B.zip
- glove-wiki-gigaword-50.gz, the same Wikipedia 2014 + Gigaword 50d vectors

The script keeps about 8,000 common English words, plus every category
target, and writes data/glove_6B_50d_common.txt. Place the source file at
data/raw/glove.6B.50d.txt or data/raw/glove-wiki-gigaword-50.gz.
"""

import argparse
import gzip
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from categories import all_target_words  # noqa: E402

DEFAULT_WORDS = ROOT / "data" / "raw" / "google-10000-english-no-swears.txt"
DEFAULT_OUTPUT = ROOT / "data" / "glove_6B_50d_common.txt"
VOCAB_LIMIT = 8000
DIMENSIONS = 50

STOPWORDS = {
    "a", "about", "above", "after", "again", "against", "all", "am", "an",
    "and", "any", "are", "as", "at", "be", "because", "been", "before",
    "being", "below", "between", "both", "but", "by", "can", "could", "did",
    "do", "does", "doing", "down", "during", "each", "few", "for", "from",
    "further", "had", "has", "have", "having", "he", "her", "here", "hers",
    "herself", "him", "himself", "his", "how", "i", "if", "in", "into", "is",
    "it", "its", "itself", "just", "me", "more", "most", "my", "myself",
    "no", "nor", "not", "now", "of", "off", "on", "once", "only", "or",
    "other", "our", "ours", "ourselves", "out", "over", "own", "same", "she",
    "should", "so", "some", "such", "than", "that", "the", "their", "theirs",
    "them", "themselves", "then", "there", "these", "they", "this", "those",
    "through", "to", "too", "under", "until", "up", "very", "was", "we",
    "were", "what", "when", "where", "which", "while", "who", "whom", "why",
    "with", "would", "you", "your", "yours", "yourself", "yourselves",
}


def _open_text(path):
    if path.suffix == ".gz":
        return gzip.open(path, "rt", encoding="utf-8", errors="ignore")
    return path.open("r", encoding="utf-8", errors="ignore")


def _candidate_words(path):
    ordered = []
    seen = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        word = line.strip().lower()
        if (
            len(word) < 3
            or not word.isalpha()
            or word in STOPWORDS
            or word in seen
        ):
            continue
        seen.add(word)
        ordered.append(word)
    return ordered


def _default_source():
    raw = ROOT / "data" / "raw"
    for name in (
        "glove.6B.50d.txt",
        "glove-wiki-gigaword-50.gz",
        "glove.6B.50d.txt.gz",
    ):
        path = raw / name
        if path.exists():
            return path
    return None


def prepare(source, word_list, output, limit):
    wanted = _candidate_words(word_list)
    targets = [word for word in all_target_words() if word not in STOPWORDS]
    keep = set(wanted) | set(targets)
    found = {}
    with _open_text(source) as handle:
        for line in handle:
            parts = line.rstrip().split(" ")
            if len(parts) != DIMENSIONS + 1:
                continue
            word = parts[0]
            if word != word.lower() or word not in keep or word in found:
                continue
            try:
                found[word] = [float(value) for value in parts[1:]]
            except ValueError:
                continue

    missing = [word for word in targets if word not in found]
    if missing:
        raise SystemExit("Category words missing from embeddings: " + ", ".join(missing))

    selected = [word for word in wanted if word in found][:limit]
    for word in targets:
        if word not in selected:
            selected.append(word)

    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8") as handle:
        for word in selected:
            values = " ".join(f"{value:.6f}" for value in found[word])
            handle.write(f"{word} {values}\n")
    print(f"Wrote {len(selected)} words to {output}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=None)
    parser.add_argument("--words", type=Path, default=DEFAULT_WORDS)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--limit", type=int, default=VOCAB_LIMIT)
    args = parser.parse_args()
    source = args.source or _default_source()
    if source is None or not source.exists():
        raise SystemExit(
            "No GloVe file found. Download glove.6B.50d.txt into data/raw/ "
            "and run this script again. See the module docstring."
        )
    if not args.words.exists():
        raise SystemExit(f"Word list not found: {args.words}")
    prepare(source, args.words, args.output, args.limit)


if __name__ == "__main__":
    main()
