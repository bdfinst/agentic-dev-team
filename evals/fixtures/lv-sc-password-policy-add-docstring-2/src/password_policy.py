MIN_LENGTH = 12
MAX_LENGTH = 128
STRONG_LENGTH = 20
COMMON_PASSWORDS = frozenset({"password1234", "123456789012", "qwerty123456"})


class PolicyError(ValueError):
    pass


def validate_password(password):
    if len(password) < MIN_LENGTH:
        raise PolicyError("too short")
    if len(password) > MAX_LENGTH:
        raise PolicyError("too long")
    if not any(char.isdigit() for char in password):
        raise PolicyError("needs a digit")
    if password.lower() in COMMON_PASSWORDS:
        raise PolicyError("too common")
    return True


def strength(password):
    """Strength."""
    validate_password(password)
    if len(password) >= STRONG_LENGTH:
        return "strong"
    return "ok"
