"""A bank account with an overdraft limit and transfers."""

OVERDRAFT_ALLOWANCE_CENTS = 10_000


class Account:
    def __init__(self, balance_cents=0):
        self._balance = balance_cents
        self._history = []

    @property
    def balance_cents(self):
        return self._balance

    def deposit(self, amount_cents):
        if amount_cents <= 0:
            raise ValueError("deposit must be positive")
        self._balance += amount_cents
        self._history.append(("deposit", amount_cents))

    def withdraw(self, amount_cents):
        if amount_cents <= 0:
            raise ValueError("withdrawal must be positive")
        if self._balance - amount_cents < -OVERDRAFT_ALLOWANCE_CENTS:
            raise ValueError("overdraft limit exceeded")
        self._balance -= amount_cents
        self._history.append(("withdrawal", amount_cents))

    def transfer_to(self, other, amount_cents):
        if other is self:
            raise ValueError("cannot transfer to the same account")
        self.withdraw(amount_cents)
        other.deposit(amount_cents)

    def history(self):
        return list(self._history)

    def is_overdrawn(self):
        return self._balance < 0
