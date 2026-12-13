import random
import time
from pathlib import Path
from unittest.mock import Mock

import pytest
from settings import (
    DEFAULTS,
    MAX_RETRIES,
    load,
    load_from,
    parse_settings,
    validate,
    with_defaults,
)


def random_rows(count):
    rng = random.Random(31337)
    return [f"key{n}={rng.randint(0, 99)}" for n in range(count)]


def test_a_row_becomes_a_key_and_value():
    parsed = parse_settings("mode=fast")
    assert parsed == {"mode": "fast"}


def test_whitespace_around_keys_and_values_is_trimmed():
    parsed = parse_settings("  retries =  5 ")
    assert parsed == {"retries": "5"}


def test_comments_and_blank_rows_are_skipped():
    raw = "# header\n\nmode=fast  # inline\n"
    parsed = parse_settings(raw)
    assert parsed == {"mode": "fast"}


def test_a_row_without_an_equals_sign_is_rejected():
    with pytest.raises(ValueError, match="line 2: expected key=value"):
        parse_settings("mode=fast\nbroken")


def test_a_value_may_contain_an_equals_sign():
    parsed = parse_settings("url=a=b")
    assert parsed == {"url": "a=b"}


def test_defaults_fill_the_missing_keys():
    merged = with_defaults({"mode": "fast"})
    assert merged == {"retries": "3", "timeout": "30", "mode": "fast"}


def test_given_values_override_the_defaults():
    merged = with_defaults({"retries": "7"})
    assert merged["retries"] == "7"


def test_the_defaults_themselves_are_valid():
    validate(dict(DEFAULTS))


def test_retries_above_the_maximum_are_rejected():
    settings = with_defaults({"retries": str(MAX_RETRIES + 1)})
    with pytest.raises(ValueError, match="retries must be between"):
        validate(settings)


def test_an_unknown_mode_is_rejected():
    settings = with_defaults({"mode": "turbo"})
    with pytest.raises(ValueError, match="mode must be safe or fast"):
        validate(settings)


def test_many_generated_rows_all_parse():
    rows = random_rows(25)
    parsed = parse_settings("\n".join(rows))
    assert len(parsed) == 25


def test_a_settings_file_loads_with_defaults(tmp_path: Path):
    path = tmp_path / "app.conf"
    path.write_text("mode=fast\n")
    settings = load(path)
    assert settings["mode"] == "fast", "mode was not read"
    assert settings["retries"] == "3", "default retries missing"
    assert settings["timeout"] == "30", "default timeout missing"


def test_settings_load_from_a_stubbed_source():
    source = Mock()
    source.read.return_value = "retries=2"
    settings = load_from(source)
    assert settings["retries"] == "2"


def test_a_comment_only_file_loads_the_defaults():
    raw = "# nothing but a comment\n"
    settings = with_defaults(parse_settings(raw))
    assert settings == DEFAULTS


def test_two_rows_with_the_same_key_keep_the_last():
    raw = Path("/srv/shared/fixtures/test_two_rows_with_the_same_key_keep_the_last.txt").read_text()
    parsed = parse_settings(raw)
    assert parsed["mode"] == "fast"


def test_a_comment_built_from_the_epoch_year_is_skipped(tmp_path: Path):
    path = tmp_path / "stamped.conf"
    path.write_text(f"# epoch year {time.gmtime(0).tm_year}\nretries=1\n")
    settings = load(path)
    assert settings["retries"] == "1"
