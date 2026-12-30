import random

import pytest

from categories import CATEGORIES, all_target_words
from embeddings import load_embeddings
from game import MAX_GUESSES, Game, calculate_score


class _Embeddings:
    warm_at = 0.3
    hot_at = 0.7

    def __init__(self):
        self.vectors = {
            "target": (1.0, 0.0),
            "beacon": (0.8, 0.6),
            "warm": (0.6, 0.8),
            "cold": (0.0, 1.0),
            "wrong": (-1.0, 0.0),
        }

    def contains(self, word):
        return word in self.vectors

    def similarity(self, left, right):
        return sum(a * b for a, b in zip(self.vectors[left], self.vectors[right]))

    def choose_beacon(self, target, _rng):
        return _rng.choice([("beacon", self.similarity("beacon", target))])


@pytest.fixture
def embeddings():
    return _Embeddings()


def new_game(embeddings, target="target"):
    return Game.new(
        "nature",
        embeddings,
        rng=random.Random(1),
        words=(target,),
    )


def test_categories_have_embedding_vocabulary_coverage():
    assert len(CATEGORIES) == 5
    assert len(all_target_words()) == 160
    embeddings = load_embeddings()
    assert all(embeddings.contains(word) for word in all_target_words())


def test_new_game_uses_category_target_and_beacon(embeddings):
    game = new_game(embeddings)

    assert game.category == "nature"
    assert game.target == "target"
    assert game.beacon == "beacon"
    assert game.beacon_similarity == pytest.approx(0.8)
    assert game.guesses_left == MAX_GUESSES
    assert game.history == []
    assert game.status == "playing"


def test_new_game_rejects_unknown_category(embeddings):
    with pytest.raises(ValueError, match="Unknown category"):
        Game.new("unknown", embeddings)


def test_guess_records_actual_cosine_and_delta_from_beacon(embeddings):
    game = new_game(embeddings)

    kind, _ = game.guess(" warm ", embeddings)

    assert kind == "guess"
    assert game.history[0]["word"] == "warm"
    assert game.history[0]["similarity"] == pytest.approx(0.6)
    assert game.history[0]["delta"] == pytest.approx(-0.2)
    assert game.history[0]["temperature"] == "warm"
    assert game.guesses_left == MAX_GUESSES - 1


def test_subsequent_trend_compares_to_previous_player_guess(embeddings):
    game = new_game(embeddings)
    game.guess("warm", embeddings)

    game.guess("cold", embeddings)

    assert game.history[1]["similarity"] == pytest.approx(0.0)
    assert game.history[1]["delta"] == pytest.approx(-0.6)
    assert game.history[1]["trend"] == "colder"


def test_invalid_unsupported_and_repeated_guesses_do_not_consume_guesses(
    embeddings,
):
    game = new_game(embeddings)

    assert game.guess("", embeddings)[0] == "invalid"
    assert game.guess("two words", embeddings)[0] == "invalid"
    assert game.guess("éclair", embeddings)[0] == "invalid"
    assert game.guess("unknown", embeddings)[0] == "unsupported"
    assert game.guess("warm", embeddings)[0] == "guess"
    assert game.guess(" WARM ", embeddings)[0] == "repeat"
    assert game.guesses_left == MAX_GUESSES - 1
    assert len(game.history) == 1


def test_exact_target_wins_and_stops_accepting_guesses(embeddings):
    game = new_game(embeddings)

    assert game.guess("target", embeddings)[0] == "win"
    assert game.status == "won"
    assert game.score == 1000 + (MAX_GUESSES - 1) * 40
    assert game.guess("warm", embeddings)[0] == "over"
    assert game.to_score_record()["outcome"] == "won"


def test_loss_after_twenty_valid_guesses_reveals_target_and_scores_best(
    embeddings,
):
    embeddings.vectors.update(
        {
            "miss" + chr(ord("a") + number // 26) + chr(ord("a") + number % 26):
            (0.2, 0.98)
            for number in range(MAX_GUESSES)
        }
    )
    game = new_game(embeddings)
    for number in range(MAX_GUESSES):
        word = "miss" + chr(ord("a") + number // 26) + chr(ord("a") + number % 26)
        result = game.guess(word, embeddings)

    assert result[0] == "loss"
    assert game.guesses_left == 0
    assert game.status == "lost"
    assert game.score == 80
    assert game.score_parts() == [
        ("Closest cosine similarity", pytest.approx(0.2)),
        ("Points", 80),
    ]
    assert game.guess("target", embeddings)[0] == "over"


def test_surrender_scores_zero_and_reveals_target(embeddings):
    game = new_game(embeddings)

    assert game.surrender()[0] == "surrender"
    assert game.status == "surrendered"
    assert game.score == 0
    assert game.to_score_record()["target"] == "target"
    assert game.guess("target", embeddings)[0] == "over"


def test_hints_progressively_deduct_from_win_and_stop_at_three(embeddings):
    game = new_game(embeddings)
    game.add_hint("A broad clue.")
    game.add_hint("A clearer clue.")
    game.add_hint("A direct clue.")

    assert [hint["difficulty"] for hint in game.hints] == [
        "Difficult",
        "Medium",
        "Easy",
    ]
    assert game.hints_used == 3
    assert game.hint_penalty == 30
    with pytest.raises(ValueError, match="all available hints"):
        game.add_hint("One more clue.")

    game.guess("target", embeddings)

    assert game.score == 1000 + (MAX_GUESSES - 1) * 40 - 30
    assert game.score_parts()[-1] == ("AI hint penalty", -30)
    assert game.to_score_record()["score"] == game.score


def test_hints_cannot_be_added_after_game_ends(embeddings):
    game = new_game(embeddings)
    game.surrender()

    with pytest.raises(ValueError, match="after the game ends"):
        game.add_hint("A clue.")


def test_guess_history_can_be_sorted_and_best_guess_is_highest_similarity(
    embeddings,
):
    game = new_game(embeddings)
    game.guess("cold", embeddings)
    game.guess("warm", embeddings)

    assert game.best_guess()["word"] == "warm"
    assert [
        entry["number"] for entry in game.ordered_history("similarity")
    ] == [2, 1]
    assert [entry["number"] for entry in game.ordered_history("chronological")] == [
        1,
        2,
    ]


def test_score_calculation_is_separate_from_game_ui():
    assert calculate_score("won", [], 3) == 1120
    assert calculate_score("lost", [0.2, 0.6], 0) == 240
    assert calculate_score("surrendered", [0.9], 12) == 0
