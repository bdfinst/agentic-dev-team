import random
import time
from pathlib import Path
from unittest.mock import Mock

from notifier import (
    MAX_SMS_LENGTH,
    QUIET_START_HOUR,
    Prefs,
    channels,
    deliver,
    fits_sms,
    in_quiet_hours,
    log_delivery,
    render,
)

NOON = time.gmtime(43_200).tm_hour


def random_names(count):
    rng = random.Random(9)
    return [rng.choice(["Ana", "Ben", "Cyd"]) for _ in range(count)]


def test_the_middle_of_the_day_is_not_quiet():
    quiet = in_quiet_hours(NOON)
    assert quiet is False


def test_the_start_hour_is_quiet():
    quiet = in_quiet_hours(QUIET_START_HOUR)
    assert quiet is True


def test_the_early_morning_is_quiet():
    quiet = in_quiet_hours(3)
    assert quiet is True


def test_email_and_push_are_the_defaults_by_day():
    chosen = channels(Prefs(), NOON, urgent=False)
    assert chosen == ["email", "push"]


def test_push_is_held_back_in_quiet_hours():
    chosen = channels(Prefs(), 23, urgent=False)
    assert chosen == ["email"]


def test_sms_is_sent_in_quiet_hours_only_when_urgent():
    chosen = channels(Prefs(email=False, sms=True, push=False), 23, urgent=True)
    assert chosen == ["sms"]


def test_non_urgent_sms_waits_for_the_morning():
    """Non urgent sms waits for the morning."""
    chosen = channels(Prefs(email=False, sms=True, push=False), 23, urgent=False)
    assert chosen == []


def test_a_template_fills_name_and_amount():
    message = render("Hi {name}, you owe {amount}", "Ana", 1_205)
    assert message == "Hi Ana, you owe 12.05"


def test_an_amount_under_a_dollar_keeps_its_leading_zero():
    message = render("{amount}", "Ana", 7)
    assert message == "0.07"


def test_a_message_at_the_limit_fits_an_sms():
    fits = fits_sms("x" * MAX_SMS_LENGTH)
    assert fits is True


def test_a_message_over_the_limit_does_not_fit_an_sms():
    fits = fits_sms("x" * (MAX_SMS_LENGTH + 1))
    assert fits is False


def test_rendering_works_for_generated_names():
    names = random_names(10)
    messages = [render("Hi {name}", name, 0) for name in names]
    assert messages == [f"Hi {name}" for name in names]


def test_delivery_counts_the_channels_the_gateway_accepted():
    gateway = Mock()
    gateway.send.return_value = True
    sent = deliver(gateway, Prefs(), NOON, "hello")
    assert sent == 2


def test_a_rejected_send_is_not_counted():
    gateway = Mock()
    gateway.send.return_value = False
    sent = deliver(gateway, Prefs(), NOON, "hello")
    assert sent == 0


def test_the_gateway_receives_the_message_text_for_email():
    gateway = Mock()
    deliver(gateway, Prefs(push=False), NOON, "hello")
    gateway.send.assert_called_once_with("email", "hello")


def test_a_template_with_a_greeting_block():
    raw = "Dear {name},\nyou owe {amount}.\nThanks"
    message = render(raw, "Ben", 250)
    assert message == "Dear Ben,\nyou owe 2.50.\nThanks"


def test_a_delivery_log_records_the_count(tmp_path: Path):
    target = tmp_path / "log.txt"
    log_delivery(target, 3)
    assert target.read_text() == "sent=3\n"

