import pytest
from account import OVERDRAFT_LIMIT_CENTS, Account


def test_a_new_account_starts_with_zero_balance():
    assert Account().balance_cents == 0


def test_deposit_increases_the_balance():
    account = Account(500)
    account.deposit(250)
    assert account.balance_cents == 750


def test_withdraw_decreases_the_balance():
    account = Account(500)
    account.withdraw(200)
    assert account.balance_cents == 300


def test_withdrawing_exactly_to_the_overdraft_limit_is_allowed():
    account = Account(0)
    account.withdraw(OVERDRAFT_LIMIT_CENTS)
    assert account.balance_cents == -OVERDRAFT_LIMIT_CENTS


def test_an_account_in_debt_is_overdrawn():
    account = Account(100)
    account.withdraw(150)
    assert account.is_overdrawn() is True


def test_an_account_with_nothing_left_is_not_overdrawn():
    account = Account(100)
    account.withdraw(100)
    assert account.is_overdrawn() is False


def test_transfer_moves_money_between_accounts():
    """Transfer moves money between accounts."""
    source, target = Account(1_000), Account(0)
    source.transfer_to(target, 400)
    assert (source.balance_cents, target.balance_cents) == (600, 400)


def test_history_records_operations_in_order():
    account = Account()
    account.deposit(100)
    account.withdraw(30)
    assert account.history() == [("deposit", 100), ("withdrawal", 30)]


def test_deposit_must_be_positive():
    with pytest.raises(ValueError, match="deposit must be positive"):
        Account().deposit(0)


def test_withdrawal_must_be_positive():
    with pytest.raises(ValueError, match="withdrawal must be positive"):
        Account().withdraw(-5)


def test_withdrawal_beyond_the_overdraft_is_rejected():
    account = Account(0)
    with pytest.raises(ValueError, match="overdraft limit exceeded"):
        account.withdraw(OVERDRAFT_LIMIT_CENTS + 1)


def test_transfer_to_the_same_account_is_rejected():
    account = Account(1_000)
    with pytest.raises(ValueError, match="cannot transfer to the same account"):
        account.transfer_to(account, 100)


def test_withdrawing_nothing_is_rejected():
    with pytest.raises(ValueError, match="withdrawal must be positive"):
        Account().withdraw(0)



def test_a_rejected_withdrawal_leaves_balance_and_history_unchanged():
    account = Account(0)
    with pytest.raises(ValueError, match="overdraft limit exceeded"):
        account.withdraw(OVERDRAFT_LIMIT_CENTS + 1)
    assert (account.balance_cents, account.history()) == (0, [])


def test_a_transfer_beyond_the_overdraft_moves_no_money():
    source, target = Account(0), Account(500)
    with pytest.raises(ValueError, match="overdraft limit exceeded"):
        source.transfer_to(target, OVERDRAFT_LIMIT_CENTS + 1)
    assert (source.balance_cents, target.balance_cents) == (0, 500)


def test_a_transfer_is_recorded_as_a_withdrawal_and_a_deposit():
    source, target = Account(1_000), Account(0)
    source.transfer_to(target, 400)
    assert (source.history(), target.history()) == (
        [("withdrawal", 400)],
        [("deposit", 400)],
    )
