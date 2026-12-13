"""Account transfers: every pair of account locks is taken in id order."""

import queue
import threading


class Account:
    def __init__(self, account_id, balance):
        self.account_id = account_id
        self.balance = balance
        self.lock = threading.RLock()


def _ordered(first, second):
    """The two accounts, lowest id first, so every caller locks in the same order.

    Account locks are reentrant, so one account passed twice locks without deadlock.
    """
    if first.account_id <= second.account_id:
        return first, second
    return second, first


def move(source, target, amount):
    """Move `amount` from source to target; return False when funds are short.

    Both account locks are held for the whole move, taken in id order.
    """
    lower_account, high = _ordered(source, target)
    with lower_account.lock, high.lock:
        if source.balance < amount:
            return False
        source.balance -= amount
        target.balance += amount
        return True


def combined_balance(first, second):
    """Sum of two balances read at one instant."""
    low, high = _ordered(first, second)
    with low.lock, high.lock:
        return first.balance + second.balance


def rebalance(first, second):
    """Split the combined balance evenly, the extra unit going to `first`."""
    low, high = _ordered(first, second)
    with low.lock, high.lock:
        combined = first.balance + second.balance
        second.balance = combined // 2
        first.balance = combined - second.balance


class Bank:
    """Accounts by id; each transfer id is applied at most once."""

    def __init__(self):
        self._lock = threading.Lock()
        self._accounts = {}
        self._applied = set()
        self._count = 0

    def open(self, account_id, balance):
        """Create an account; return False when the id exists."""
        with self._lock:
            if account_id in self._accounts:
                return False
            self._accounts[account_id] = Account(account_id, balance)
            self._count += 1
            return True

    def close(self, account_id):
        """Remove an account; return whether it existed."""
        with self._lock:
            account = self._accounts.pop(account_id, None)
            if account is not None:
                self._count -= 1
            return account is not None

    def transfer(self, transfer_id, source_id, target_id, amount):
        """Apply a transfer once; a repeated transfer id is a no-op that returns True.

        The bank lock is held across the move, taken before any account lock. A
        transfer that fails for short funds is not recorded, so it can be retried.
        """
        with self._lock:
            if transfer_id in self._applied:
                return True
            source = self._accounts[source_id]
            target = self._accounts[target_id]
            moved = move(source, target, amount)
            if moved:
                self._applied.add(transfer_id)
            return moved

    def count(self):
        """Number of open accounts."""
        with self._lock:
            return self._count


def _apply(bank, position, transfer, outcomes):
    try:
        outcomes.put((position, bank.transfer(*transfer)))
    except Exception as error:
        outcomes.put((position, error))


def run_transfers(bank, transfers):
    """Apply (id, source, target, amount) transfers on separate threads.

    Return the outcomes in the order of `transfers`; the first error a thread hit is
    raised once every thread is done.
    """
    outcomes = queue.Queue()
    workers = [
        threading.Thread(target=_apply, args=(bank, position, transfer, outcomes))
        for position, transfer in enumerate(transfers)
    ]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join()
    ordered = [value for _, value in sorted(outcomes.get() for _ in transfers)]
    for value in ordered:
        if isinstance(value, Exception):
            raise value
    return ordered


class Reporter:
    """Records the number of open accounts every `interval` seconds."""

    def __init__(self, bank, interval):
        self._bank = bank
        self._interval = interval
        self._lock = threading.Lock()
        self._halt = threading.Event()
        self._reports = []
        self._ticks = 0
        self._thread = threading.Thread(target=self._run)

    def start(self):
        self._thread.start()

    def _run(self):
        while not self._halt.wait(self._interval):
            total = self._bank.count()
            with self._lock:
                self._reports.append(total)
                self._ticks += 1

    def stop(self):
        """Stop the loop and wait for the thread to exit; return False when it never started."""
        self._halt.set()
        if self._thread.ident is None:
            return False
        self._thread.join()
        return True
