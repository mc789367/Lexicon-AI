"""Saved Vector Voyager results for a logged-in player."""

from datetime import datetime, timezone

from pymongo.errors import DuplicateKeyError


def record_score(scores, username, result):
    document = {
        "username": username,
        "game_id": result["game_id"],
        "category": result["category"],
        "target": result["target"],
        "outcome": result["outcome"],
        "score": result["score"],
        "guesses_used": result["guesses_used"],
        "best_similarity": result["best_similarity"],
        "best_word": result["best_word"],
        "created_at": datetime.now(timezone.utc),
    }
    try:
        scores.insert_one(document)
    except DuplicateKeyError:
        return False
    return True


def recent_scores(scores, username, limit=8):
    cursor = (
        scores.find({"username": username})
        .sort("created_at", -1)
        .limit(limit)
    )
    records = []
    for document in cursor:
        item = dict(document)
        item.pop("_id", None)
        records.append(item)
    return records


def best_score(scores, username):
    document = scores.find_one({"username": username}, sort=[("score", -1)])
    if document is None:
        return None
    return int(document["score"])
