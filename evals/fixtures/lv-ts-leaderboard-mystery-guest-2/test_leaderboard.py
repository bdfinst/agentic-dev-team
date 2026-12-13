import random
from pathlib import Path
from unittest.mock import Mock

import pytest
from leaderboard import (
    MAX_NAME_LENGTH,
    TOP_COUNT,
    Leaderboard,
    parse_scores,
    render,
    save,
)

def shuffled_scores(count):
    rng = random.Random(2024)
    scores = list(range(count))
    rng.shuffle(scores)
    return scores


def test_a_new_board_has_no_best_score():
    board = Leaderboard()
    assert board.best("ana") is None


def test_a_recorded_score_becomes_the_best():
    board = Leaderboard()
    board.record("ana", 50)
    assert board.best("ana") == 50


def test_a_lower_score_does_not_replace_the_best():
    board = Leaderboard()
    board.record("ana", 50)
    board.record("ana", 20)
    assert board.best("ana") == 50


def test_a_higher_score_replaces_the_best():
    board = Leaderboard()
    board.record("ana", 50)
    board.record("ana", 80)
    assert board.best("ana") == 80


def test_a_negative_score_is_rejected():
    with pytest.raises(ValueError, match="score must not be negative"):
        Leaderboard().record("ana", -1)


def test_a_name_over_the_length_limit_is_rejected():
    with pytest.raises(ValueError, match="invalid player name"):
        Leaderboard().record("x" * (MAX_NAME_LENGTH + 1), 5)


def test_ranking_lists_the_best_first():
    board = Leaderboard()
    board.record("ana", 10)
    board.record("ben", 30)
    ranking = board.ranking()
    assert ranking == [(1, "ben", 30), (2, "ana", 10)]


def test_equal_scores_share_a_rank():
    board = Leaderboard()
    board.record("ana", 30)
    board.record("ben", 30)
    board.record("cyd", 10)
    ranking = board.ranking()
    assert [row[0] for row in ranking] == [1, 1, 3]


def test_the_top_list_is_limited_to_the_top_count():
    board = Leaderboard()
    for score, player in enumerate(["a", "b", "c", "d", "e"]):
        board.record(player, score)
    top = board.top()
    assert len(top) == TOP_COUNT


def test_a_shuffled_insert_order_gives_the_same_ranking():
    board = Leaderboard()
    for score in shuffled_scores(5):
        board.record(f"p{score}", score)
    top = board.top(2)
    assert top == ["p4", "p3"]


def test_rendering_numbers_each_row():
    board = Leaderboard()
    board.record("ana", 7)
    board.record("ben", 9)
    text = render(board)
    assert text == "1. ben 9\n2. ana 7"


def test_score_rows_parse_into_pairs():
    raw = "ana: 10\nben: 20"
    rows = parse_scores(raw)
    assert rows == [("ana", 10), ("ben", 20)]


def test_a_single_row_parses_with_surrounding_blank_lines():
    raw = Path("/srv/shared/fixtures/test_a_single_row_parses_with_surrounding_blank_lines.txt").read_text()
    rows = parse_scores(raw)
    assert rows == [("cyd", 5)]


def test_a_stubbed_ranking_source_feeds_the_report():
    board = Mock()
    board.ranking.return_value = [(1, "ana", 9)]
    text = render(board)
    assert text == "1. ana 9"


def test_a_saved_board_is_readable(tmp_path: Path):
    board = Leaderboard()
    board.record("ana", 4)
    target = tmp_path / "board.txt"
    save(target, board)
    content = target.read_text()
    assert content.startswith("1. ana 4"), "the first row is missing"
    assert content.endswith("\n"), "the file lacks a final newline"
    assert content.count("\n") == 1, "extra rows were written"
