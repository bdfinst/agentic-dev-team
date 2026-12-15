"""Webhook intake: each delivery id is processed at most once, even when retried.

The one exception is `replay`, which an operator calls to run stored deliveries again.
"""

import asyncio


class Intake:
    """Receives deliveries from a sender that retries on timeout.

    `_lock` guards the claim of a delivery id (`_processed`, `_in_flight`),
    `accepted` and `_closed`. The handler and the save run as one task outside
    the lock, so a retry that arrives mid-flight waits for that task instead of
    reading the store early. The stored result of a repeated id is loaded under the lock, so
    `shutdown` cannot close the store mid-load.
    """

    def __init__(self, handler, store):
        self._handler = handler
        self._store = store
        self._lock = asyncio.Lock()
        self._processed = set()
        self._in_flight = {}
        self._closed = False
        self.accepted = 0

    async def _process(self, delivery_id, payload):
        try:
            result = await self._handler(payload)
            await self._store.save(delivery_id, result)
        except BaseException:
            async with self._lock:
                self._processed.discard(delivery_id)
                self._in_flight.pop(delivery_id, None)
            raise
        async with self._lock:
            self._in_flight.pop(delivery_id, None)
        return result

    async def receive(self, delivery_id, payload):
        """Process a delivery once; a repeated delivery id returns the first result.

        A delivery whose handler or save failed is forgotten, so its retry runs the
        handler again; a handler must tolerate a repeat after a failed save.
        """
        async with self._lock:
            if self._closed:
                raise RuntimeError("intake is shut down")
            task = self._in_flight.get(delivery_id)
            if task is None and delivery_id not in self._processed:
                self._processed.add(delivery_id)
                self.accepted += 1
                task = asyncio.ensure_future(self._process(delivery_id, payload))
                self._in_flight[delivery_id] = task
            elif task is None:
                return await self._store.load(delivery_id)
        return await asyncio.shield(task)

    async def receive_many(self, deliveries):
        """Receive (id, payload) pairs concurrently; return the results in order.

        The first failure is raised; the other deliveries still run to completion.
        """
        results = await asyncio.gather(
            *(self.receive(delivery_id, payload) for delivery_id, payload in deliveries)
        )
        return list(results)

    async def forget(self, delivery_id):
        """Allow a delivery id to be processed again; return True when it was known.

        An id still being processed is kept, and the call returns False.
        """
        async with self._lock:
            if delivery_id in self._in_flight:
                return False
            known = delivery_id in self._processed
            self._processed.discard(delivery_id)
            return known

    async def replay(self, delivery_ids):
        """Run the handler again on each stored payload that is not in flight, saving each result.

        A replay that fails is forgotten like a failed delivery.
        """
        results = []
        for delivery_id in delivery_ids:
            async with self._lock:
                if self._closed:
                    raise RuntimeError("intake is shut down")
                if delivery_id in self._in_flight:
                    continue
                payload = await self._store.payload(delivery_id)
                self._processed.add(delivery_id)
                task = asyncio.ensure_future(self._process(delivery_id, payload))
                self._in_flight[delivery_id] = task
            results.append(await asyncio.shield(task))
        return results

    async def count(self):
        """Deliveries accepted so far."""
        async with self._lock:
            return self.accepted

    async def shutdown(self):
        """Refuse new deliveries, wait for those in flight, then close the store."""
        async with self._lock:
            self._closed = True
            waiting = list(self._in_flight.values())
        await asyncio.gather(*waiting, return_exceptions=True)
        await self._store.close()
