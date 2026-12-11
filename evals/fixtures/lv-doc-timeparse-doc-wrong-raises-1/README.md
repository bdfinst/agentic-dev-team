# durations

Parse and format human-friendly durations such as `1h30m`.

Supported units are `d` (days), `h` (hours), `m` (minutes) and `s` (seconds).

## Functions

- `parse_duration(text)` returns whole seconds.
- `format_duration(seconds, short=False)` writes seconds as text.
- `add_durations(*texts)` adds several duration strings.
- `to_timedelta(text)` returns a `timedelta`.
- `clamp_duration(seconds, minimum=0, maximum=86400)` limits a value to a range.
- `split_duration(seconds)` returns a tuple of hours, minutes and seconds.

## Example

```python
from durations import add_durations, format_duration, parse_duration

total = add_durations("1h", "45m")
print(format_duration(total, short=True))
print(parse_duration("2d 3h"))
```
