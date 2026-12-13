"""User directory: look users up by id, with batched queries and a bounded cache."""

import queue
import sqlite3
from collections import OrderedDict, deque
from contextlib import closing
from functools import lru_cache
from urllib.request import urlopen

USERS_SQL = "SELECT id, name, team FROM user WHERE id IN ({marks})"
TEAMS_SQL = "SELECT id, name FROM team"
ROLE_SQL = "SELECT level FROM role WHERE name = ?"
SEARCH_SQL = "SELECT id, name FROM user WHERE name LIKE ? ESCAPE '\\' LIMIT ?"
AVATAR_URL = "https://avatars.example/{user_id}.png"
AVATAR_TIMEOUT = 2
CACHE_SIZE = 1000
RECENT_LOOKUPS = 50
BATCH = 500


@lru_cache(maxsize=512)
def initials(name):
    """Initials of a display name: 'Ada Lovelace' gives 'AL'."""
    return "".join(part[0].upper() for part in name.split())


class UserCache:
    """Maps user ids to records; the oldest entries leave once CACHE_SIZE is exceeded."""

    def __init__(self):
        self._records = OrderedDict()
        self.recent = deque(maxlen=RECENT_LOOKUPS)
        self.refresh_requests = queue.Queue(maxsize=CACHE_SIZE)

    def put(self, user_id, record):
        """Store a record and evict the oldest one when the cache is over its size."""
        self._records[user_id] = record
        if len(self._records) > CACHE_SIZE:
            self._records.popitem(last=False)

    def get(self, user_id):
        """The cached record or None; the id is remembered as a recent lookup."""
        self.recent.append(user_id)
        return self._records.get(user_id)


def load_users(db_path, user_ids):
    """Records for `user_ids` from one query per BATCH ids, with team names from one more query.

    Return the user records and the team names by id.
    """
    ids = list(user_ids)
    with closing(sqlite3.connect(db_path)) as conn:
        rows = []
        for start in range(0, len(ids), BATCH):
            group = ids[start : start + BATCH]
            marks = ",".join("?" * len(group))
            rows.extend(conn.execute(USERS_SQL.format(marks=marks), group))
        teams = dict(conn.execute(TEAMS_SQL))
        users = []
        for user_id, name, team_id in rows:
            team = teams.get(team_id)
            users.append({"id": user_id, "name": name, "team": team})
    return users, teams


def access_levels(db_path, names):
    """Access level per name: 'admin' gets the admin level, everyone else level 1.

    Return the levels and the admin level.
    """
    with closing(sqlite3.connect(db_path)) as conn:
        admin_level = conn.execute(ROLE_SQL, ("admin",)).fetchone()[0]
        levels = {}
        for name in names:
            levels[name] = 1
            if name == "admin":
                levels[name] = conn.execute(ROLE_SQL, ("admin",)).fetchone()[0]
    return levels, admin_level


def search(db_path, prefix, limit=50):
    """Up to `limit` users whose name starts with `prefix`."""
    with closing(sqlite3.connect(db_path)) as conn:
        escaped = prefix.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        cursor = conn.execute(SEARCH_SQL, (escaped + "%", limit))
        return cursor.fetchall()


def avatar_exists(user_id):
    """True when the avatar service answers 200 within AVATAR_TIMEOUT seconds."""
    with urlopen(AVATAR_URL.format(user_id=user_id), timeout=AVATAR_TIMEOUT) as reply:
        return reply.status == 200
