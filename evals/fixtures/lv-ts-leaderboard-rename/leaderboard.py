"""A game leaderboard: score entries, ranking with ties, and a top-N report."""

from pathlib import Path

TOP_LIST_SIZE = 3
MAX_NAME_LENGTH = 12


class Leaderboard:
    def __init__(self) -> None:
        self._scores: dict[str, int] = {}

    def record(self, player: str, score: int) -> None:
        if not player or len(player) > MAX_NAME_LENGTH:
            raise ValueError("invalid player name")
        if score < 0:
            raise ValueError("score must not be negative")
        self._scores[player] = max(score, self._scores.get(player, 0))

    def best(self, player: str) -> int | None:
        return self._scores.get(player)

    def ranking(self) -> list[tuple[int, str, int]]:
        """(rank, player, score), best first; equal scores share a rank."""
        ordered = sorted(self._scores.items(), key=lambda item: (-item[1], item[0]))
        rows = []
        previous_score, rank = None, 0
        for position, (player, score) in enumerate(ordered, start=1):
            if score != previous_score:
                rank = position
                previous_score = score
            rows.append((rank, player, score))
        return rows

    def top(self, count: int = TOP_LIST_SIZE) -> list[str]:
        return [player for _, player, _ in self.ranking()[:count]]


def parse_scores(text: str) -> list[tuple[str, int]]:
    rows = []
    for row in text.strip().splitlines():
        player, score = row.split(":")
        rows.append((player.strip(), int(score)))
    return rows


def render(board: Leaderboard) -> str:
    return "\n".join(f"{rank}. {player} {score}" for rank, player, score in board.ranking())


def save(path: Path, board: Leaderboard) -> None:
    path.write_text(render(board) + "\n")
