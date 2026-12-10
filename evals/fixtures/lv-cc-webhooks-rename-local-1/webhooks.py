"""Webhook intake: each delivery id is processed at most once, even when retried."""

import asyncio


class Intake:
    """Receives deliveries from a sender that retries on timeout.

    `_lock` guards `_processed`, `_in_flight` and `accepted`; the handler itself
    runs as a task outside the lock.
    """

    def __init__(self, handler, store):
        self._handler = handler
        self._store = store
        self._lock = asyncio.Lock()
        self._processed = set()
        self._in_flight = {}
        self.accepted = 0

    async def receive(self, delivery_id, payload):
        """Process a delivery once; a repeated delivery id returns the stored result."""
        async with self._lock:
            if delivery_id in self._processed:
                return await self._store.load(delivery_id)
            self._processed.add(delivery_id)
            self.accepted += 1
            task = asyncio.ensure_future(self._handler(payload))
            self._in_flight[delivery_id] = task
        result = await task
        await self._store.save(delivery_id, result)
        self._in_flight.pop(delivery_id, None)
        return result

    async def receive_many(self, deliveries):
        """Receive (id, payload) pairs concurrently; return the results in order."""
        results = await asyncio.gather(
            *(self.receive(delivery_id, payload) for delivery_id, payload in deliveries)
        )
        return list(results)

    async def forget(self, delivery_id):
        """Allow a delivery id to be processed again; return True when it was known."""
        async with self._lock:
            known = delivery_id in self._processed
            self._processed.discard(delivery_id)
            return known

    async def replay(self, delivery_ids):
        """Run the handler again on each stored payload; return the new results."""
        results = []
        for delivery_id in delivery_ids:
            payload = await self._store.payload(delivery_id)
            results.append(await self._handler(payload))
        return results

    async def count(self):
        """Deliveries accepted so far."""
        async with self._lock:
            return self.accepted

    async def shutdown(self):
        """Wait for handlers in flight, then close the store."""
        async with self._lock:
            waiting = list(self._in_flight.values())
            self._in_flight.clear()
        await asyncio.gather(*waiting)
        await self._store.close()
