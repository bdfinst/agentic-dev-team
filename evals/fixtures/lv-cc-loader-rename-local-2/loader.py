"""A load-once async cache: callers share one load per key."""

import asyncio


class LoadingCache:
    """Caches `loader(key)` results.

    The lock is held across each load, so two callers never load one key twice.
    """

    def __init__(self, loader, timeout=5.0):
        self._loader = loader
        self._timeout = timeout
        self._lock = asyncio.Lock()
        self._values = {}
        self.loads = 0

    async def _fetch(self, key):
        """The cached value for `key` and whether this call loaded it."""
        async with self._lock:
            if key in self._values:
                return self._values[key], False
            value = await self._loader(key)
            self._values[key] = value
            self.loads += 1
            return value, True

    async def get(self, key):
        """Return the cached value for `key`, loading it on the first miss."""
        value, _ = await self._fetch(key)
        return value

    async def get_many(self, keys):
        """Values for `keys`, in order."""
        results = []
        for key in keys:
            results.append(await self.get(key))
        return results

    async def refresh(self, key):
        """Reload `key` unconditionally and return the new value."""
        async with self._lock:
            value = await self._loader(key)
            self._values[key] = value
            self.loads += 1
            return value

    async def invalidate(self, key):
        """Drop a cached key; return True when it was cached."""
        async with self._lock:
            existed = key in self._values
            self._values.pop(key, None)
            return existed

    async def close(self):
        """Clear the cache and the load counter."""
        async with self._lock:
            self._values.clear()
            self.loads = 0

    async def warm(self, keys):
        """Load all keys, one load at a time under the lock; return how many loads this call performed."""
        fetched = await asyncio.gather(*(self._fetch(key) for key in keys))
        return sum(1 for _, loaded in fetched if loaded)

    async def get_or_default(self, key, default):
        """The value for `key`, or `default` when waiting for the lock and loading it
        take longer than the timeout."""
        try:
            return await asyncio.wait_for(self.get(key), timeout=self._timeout)
        except (TimeoutError, asyncio.TimeoutError):
            return default

    async def get_with_retry(self, key, attempts=3):
        """Try `get` up to `attempts` times, pausing between tries.

        The last OSError is re-raised when every attempt fails.
        """
        for attempt in range(attempts):
            try:
                return await self.get(key)
            except OSError:
                if attempt == attempts - 1:
                    raise
                await asyncio.sleep(0.1 * (attempt + 1))
        return None
