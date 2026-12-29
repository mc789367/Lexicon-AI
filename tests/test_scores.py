from pymongo.errors import DuplicateKeyError

from scores import best_score, recent_scores, record_score


class _Cursor:
    def __init__(self, documents):
        self.documents = documents

    def sort(self, key, direction):
        self.documents.sort(key=lambda item: item[key], reverse=direction < 0)
        return self

    def limit(self, count):
        self.documents = self.documents[:count]
        return self

    def __iter__(self):
        return iter(self.documents)


class _Scores:
    def __init__(self):
        self.documents = []

    def insert_one(self, document):
        if any(
            item["username"] == document["username"]
            and item["game_id"] == document["game_id"]
            for item in self.documents
        ):
            raise DuplicateKeyError("duplicate score")
        self.documents.append(document)

    def find(self, query):
        return _Cursor(
            [
                dict(item)
                for item in self.documents
                if item["username"] == query["username"]
            ]
        )

    def find_one(self, query, sort):
        documents = [
            item
            for item in self.documents
            if item["username"] == query["username"]
        ]
        if not documents:
            return None
        field, direction = sort[0]
        return max(documents, key=lambda item: item[field]) if direction < 0 else min(
            documents, key=lambda item: item[field]
        )


def _result(game_id, score):
    return {
        "game_id": game_id,
        "category": "nature",
        "target": "glacier",
        "outcome": "won",
        "score": score,
        "guesses_used": 3,
        "best_similarity": 0.8,
        "best_word": "ice",
    }


def test_score_is_saved_once_and_retrievable_for_the_player():
    scores = _Scores()

    assert record_score(scores, "player", _result("game-1", 1100))
    assert not record_score(scores, "player", _result("game-1", 1100))

    assert recent_scores(scores, "player")[0]["score"] == 1100
    assert best_score(scores, "player") == 1100
    assert recent_scores(scores, "other") == []


def test_best_score_selects_highest_result():
    scores = _Scores()
    record_score(scores, "player", _result("game-1", 500))
    record_score(scores, "player", _result("game-2", 1200))

    assert best_score(scores, "player") == 1200
