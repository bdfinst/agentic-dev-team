# textkit

Small text helpers for slugs, truncation, word wrapping and digit masking.

## Functions

- `slugify(text, max_length=60)` builds a URL slug from a title.
- `truncate(text, width, marker="...")` shortens text and appends a marker.
- `word_count(text)` counts words.
- `wrap_words(text, width)` breaks text into lines of at most `width` characters.
- `mask_digits(text, keep_last=4, mask="*")` hides all but the last digits.
- `initials(name)` returns the initials of a name.

## Example

```python
from textkit import mask_digits, slugify, truncate

print(slugify("Hello, World!", max_length=20))
print(truncate("A very long headline", limit=12))
print(mask_digits("4111 1111 1111 1234", keep_last=4))
```
