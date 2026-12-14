# bus

A small in-process publish and subscribe bus.

## EventBus

`EventBus(max_handlers=20)` creates an empty bus. One topic may hold at most `max_handlers` handlers.

- `subscribe(topic, handler)` registers a handler.
- `unsubscribe(topic, handler)` removes a handler and returns whether it was registered.
- `publish(topic, payload=None)` calls every handler of the topic and returns how many ran without raising.
- `topics()` lists the topics that have handlers.
- `clear(topic=None)` removes the handlers of one topic, or of all topics.
- `replay(topic)` re-sends the last payload of a topic.

A handler that raises is logged and does not stop the other handlers.

## Example

```python
from bus import EventBus

bus = EventBus()
bus.subscribe("order.paid", print)
count = bus.publish("order.paid", {"id": 42})
```
