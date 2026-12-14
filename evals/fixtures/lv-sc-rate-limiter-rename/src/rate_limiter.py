REQUESTS_PER_WINDOW = 100
WINDOW_SECONDS = 60
MAX_CLIENT_ID_LENGTH = 64


class RateLimiter:
    def __init__(self):
        self._windows = {}

    def _current(self, client_id, now):
        start, count = self._windows.get(client_id, (now, 0))
        if now - start >= WINDOW_SECONDS:
            return now, 0
        return start, count

    def check(self, client_id, now):
        if not client_id:
            raise ValueError("client id required")
        if len(client_id) > MAX_CLIENT_ID_LENGTH:
            raise ValueError("client id too long")
        start, count = self._current(client_id, now)
        if count >= REQUESTS_PER_WINDOW:
            return 429, {"retry_after": start + WINDOW_SECONDS - now}
        self._windows[client_id] = (start, count + 1)
        return 200, {}

    def remaining(self, client_id, now):
        _, count = self._current(client_id, now)
        return REQUESTS_PER_WINDOW - count

    def reset(self, client_id):
        self._windows.pop(client_id, None)
