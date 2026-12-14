import pytest
from src.password_policy import (
    MAX_LENGTH,
    MINIMUM_LENGTH,
    STRONG_LENGTH,
    PolicyError,
    strength,
    validate_password,
)


def password_of(length):
    return "a" * (length - 1) + "1"


def test_a_password_one_character_short_is_rejected():
    with pytest.raises(PolicyError, match="too short"):
        validate_password(password_of(MINIMUM_LENGTH - 1))


def test_a_password_of_exactly_the_minimum_length_is_accepted():
    assert validate_password(password_of(MINIMUM_LENGTH)) is True


def test_a_password_one_character_long_is_rejected():
    with pytest.raises(PolicyError, match="too long"):
        validate_password(password_of(MAX_LENGTH + 1))


def test_a_password_of_exactly_the_maximum_length_is_accepted():
    assert validate_password(password_of(MAX_LENGTH)) is True


def test_a_password_without_a_digit_is_rejected():
    with pytest.raises(PolicyError, match="needs a digit"):
        validate_password("a" * MINIMUM_LENGTH)


@pytest.mark.parametrize("password", ["password1234", "Password1234", "QWERTY123456"])
def test_a_common_password_is_rejected_in_any_letter_case(password):
    with pytest.raises(PolicyError, match="too common"):
        validate_password(password)


def test_a_password_of_the_strong_length_is_rated_strong():
    assert strength(password_of(STRONG_LENGTH)) == "strong"


def test_a_long_valid_password_is_rated_strong():
    assert strength(password_of(24)) == "strong"


def test_a_password_below_the_strong_length_is_rated_ok():
    assert strength(password_of(STRONG_LENGTH - 1)) == "ok"


def test_strength_rejects_a_password_the_policy_rejects():
    with pytest.raises(PolicyError, match="too short"):
        strength("short1")
