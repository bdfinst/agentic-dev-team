"""A small account ledger: deposits, withdrawals, transfers and statements."""

OVERDRAFT_LIMIT = 200


class Ledger:
    """Account balances in cents.

    A balance may fall to minus OVERDRAFT_LIMIT but never below it.
    """

    def __init__(self):
        self._balances = {}
        self._history = []

    def balance(self, account):
        """Current balance; 0 for an account with no postings."""
        return self._balances.get(account, 0)

    def deposit(self, account, amount):
        """Add `amount` and return the new balance.

        Raises ValueError when amount is not positive.
        """
        if amount <= 0:
            raise ValueError("amount must be positive")
        self._balances[account] = self.balance(account) + amount
        self._history.append((account, amount))
        return self._balances[account]

    def withdraw(self, account, amount):
        """Subtract `amount` and return the new balance.

        The balance may go down to, but not below, minus OVERDRAFT_LIMIT.
        Raises ValueError when amount is not positive or the withdrawal would
        pass the limit.
        """
        if amount <= 0:
            raise ValueError("amount must be positive")
        new_balance = self.balance(account) - amount
        if new_balance < -OVERDRAFT_LIMIT:
            raise ValueError(f"overdraft limit exceeded for {account}")
        self._balances[account] = new_balance
        self._history.append((account, -amount))
        return new_balance

    def transfer(self, source, target, amount):
        """Move `amount` from `source` to `target`.

        Raises ValueError when source and target are the same account.
        """
        if source == target:
            raise ValueError("source and target must differ")
        self.withdraw(source, amount)
        self.deposit(target, amount)

    def statement(self, account):
        """Postings for `account` in order, as (position, amount) pairs.

        Positions start at 1.
        """
        rows = []
        position = 0
        for who, amount in self._history:
            if who == account:
                position += 1
                rows.append((position, amount))
        return rows

    def is_overdrawn(self, account):
        """True when the balance is below zero; zero itself is not overdrawn."""
        return self.balance(account) < 0

    def summary(self, account):
        """Text such as 'acct-1: 150 cents', with ' (overdrawn)' appended when overdrawn."""
        message = f"{account}: {self.balance(account)} cents"
        if self.is_overdrawn(account):
            message = message + " (overdrawn)"
        return message
