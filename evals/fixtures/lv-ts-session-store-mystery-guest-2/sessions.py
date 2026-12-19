"""An in-memory session store with a time-to-live and a per-user session cap."""

from pathlib import Path

DEFAULT_TTL_SECONDS = 1_800
MAX_SESSIONS_PER_USER = 3


class SessionStore:
    def __init__(self, clock, ttl_seconds: int = DEFAULT_TTL_SECONDS):
        self._clock = clock
        self._ttl = ttl_seconds
        self._sessions: dict[str, tuple[str, float]] = {}

    def open(self, user: str, token: str) -> None:
        if len(self.tokens_for(user)) >= MAX_SESSIONS_PER_USER:
            raise ValueError("too many sessions")
        self._sessions[token] = (user, self._clock())

    def is_active(self, token: str) -> bool:
        entry = self._sessions.get(token)
        return entry is not None and self._clock() - entry[1] < self._ttl

    def user_of(self, token: str) -> str | None:
        entry = self._sessions.get(token)
        return entry[0] if entry and self.is_active(token) else None

    def tokens_for(self, user: str) -> list[str]:
        return sorted(
            token
            for token, (owner, _) in self._sessions.items()
            if owner == user and self.is_active(token)
        )

    def close(self, token: str) -> None:
        self._sessions.pop(token, None)

    def purge_expired(self) -> int:
        stale = [t for t in self._sessions if not self.is_active(t)]
        for token in stale:
            del self._sessions[token]
        return len(stale)


def parse_token_list(text: str) -> list[str]:
    return [part.strip() for part in text.split(",") if part.strip()]


def export_tokens(path: Path, store: SessionStore, user: str) -> None:
    path.write_text("\n".join(store.tokens_for(user)) + "\n")
