# settings

Layered settings: a JSON file, then environment variables, then explicit values.

## Functions

- `parse_bool(text)` reads a boolean from words such as `yes` or `0`.
- `merge(base, override)` combines two mappings, with the second winning.
- `read_json(path)` reads a settings file and returns `{}` when it is missing.
- `from_env(prefix, environ=None)` collects variables that start with a prefix.
- `get_int(settings, key, default=None)` reads an integer setting.
- `load(path, prefix="APP_", **overrides)` builds the final settings.

## Example

```python
from pathlib import Path

from settings import get_int, load

config = load_settings(Path("app.json"), prefix="MYAPP_", debug="no")
port = get_int(config, "port", default=8080)
```
