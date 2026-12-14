"""A small in-process publish and subscribe bus."""

from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Callable
from typing import Any

logger = logging.getLogger(__name__)

Handler = Callable[[Any], None]


class EventBus:
    """Deliver published payloads to the handlers subscribed to a topic."""

    def __init__(self, max_handlers: int = 20) -> None:
        """Create an empty bus.

        Args:
            max_handlers (int): Most handlers one topic may have. Defaults to 20.
        """
        self.max_handlers = max_handlers
        self._handlers: dict[str, list[Handler]] = defaultdict(list)

    def subscribe(self, topic: str, handler: Handler) -> None:
        """Register a handler for a topic.

        Args:
            topic (str): The topic name, such as "order.paid".
            handler (Callable): Called with the payload of each published event.

        Raises:
            ValueError: If the topic already has max_handlers handlers.
        """
        handlers = self._handlers[topic]
        if len(handlers) >= self.max_handlers:
            raise ValueError(f"too many handlers for {topic!r}")
        handlers.append(handler)

    def unsubscribe(self, topic: str, handler: Handler) -> bool:
        """Remove a handler from a topic.

        Args:
            topic (str): The topic name the handler was registered for.
            handler (Callable): The handler to remove.

        Returns:
            bool: True if the handler was registered, False otherwise.
        """
        handlers = self._handlers.get(topic, [])
        if handler in handlers:
            handlers.remove(handler)
            return True
        return False

    def publish(self, topic: str, payload: Any = None) -> int:
        """Send a payload to every handler of a topic, in subscription order.

        A handler that raises does not stop the others; the error is logged.

        Args:
            topic (str): The topic name to publish on.
            payload (Any): Passed unchanged to each handler. Defaults to None.

        Returns:
            int: The number of handlers that were subscribed to the topic.
        """
        delivered = 0
        # copy so a handler can unsubscribe itself while running
        for handler in list(self._handlers.get(topic, [])):
            try:
                handler(payload)
            except Exception:
                logger.exception("handler failed for topic %s", topic)
            else:
                delivered += 1
        return delivered

    def topics(self) -> list[str]:
        """List the topics that have at least one handler.

        Returns:
            list[str]: The topic names in alphabetical order.
        """
        return sorted(topic for topic, handlers in self._handlers.items() if handlers)

    def clear(self, topic: str | None = None) -> None:
        """Remove handlers.

        Args:
            topic (str | None): The topic to empty, or None to empty every topic.
        """
        if topic is None:
            self._handlers.clear()
        else:
            self._handlers.pop(topic, None)
