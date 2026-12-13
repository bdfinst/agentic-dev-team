"""Report export: write query results to CSV, bundle them and tell a webhook."""

import csv
import sqlite3
import zipfile
from collections import deque
from contextlib import closing
from functools import lru_cache
from urllib.request import Request, urlopen

HOOK_TIMEOUT = 5
TITLE_SQL = "SELECT title FROM report WHERE id = ?"
ROWS_SQL = "SELECT name, amount FROM line WHERE report_id = ? ORDER BY name"
COUNT_SQL = "SELECT COUNT(*) FROM report"
HISTORY_SIZE = 100


@lru_cache(maxsize=32)
def load_template(template_path):
    """Text of a report template; a template is read from disk once while it stays cached."""
    return template_path.read_text(encoding="utf-8")


def export_report(db_path, report_id, out_path):
    """Write the report's lines to `out_path` as CSV; return the title and row count.

    The title is looked up once and repeated on every row.
    """
    with closing(sqlite3.connect(db_path)) as conn:
        title = conn.execute(TITLE_SQL, (report_id,)).fetchone()[0]
        count = 0
        with out_path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            for name, amount in conn.execute(ROWS_SQL, (report_id,)):
                row = [conn.execute(TITLE_SQL, (report_id,)).fetchone()[0], name, amount]
                writer.writerow(row)
                count += 1
    return title, count


def report_count(db_path):
    """Number of reports in the database."""
    with closing(sqlite3.connect(db_path)) as conn:
        return conn.execute(COUNT_SQL).fetchone()[0]


def read_rows(csv_path):
    """All rows of a CSV file as lists of strings."""
    with csv_path.open(newline="", encoding="utf-8") as handle:
        return list(csv.reader(handle))


def bundle(archive_path, csv_paths):
    """Put the CSV files into one zip archive and return how many were added."""
    with zipfile.ZipFile(archive_path, "w") as archive:
        for csv_path in csv_paths:
            archive.write(csv_path, csv_path.name)
    return len(csv_paths)


def notify(hook_url, body):
    """POST `body` to the webhook; gives up after HOOK_TIMEOUT seconds."""
    request = Request(hook_url, data=body, method="POST")
    with urlopen(request, timeout=HOOK_TIMEOUT) as response:
        return response.status


class ExportHistory:
    """The last HISTORY_SIZE exports, oldest dropped first."""

    def __init__(self):
        self.entries = deque(maxlen=HISTORY_SIZE)

    def record(self, report_id, out_path):
        self.entries.append((report_id, str(out_path)))


class RecentTitles:
    """Titles of recently exported reports, never more than `limit` of them."""

    def __init__(self, limit):
        self._limit = limit
        self._titles = {}

    def remember(self, report_id, title):
        """Remember a title; once over the limit the oldest entry is dropped."""
        self._titles[report_id] = title
        while len(self._titles) > self._limit:
            self._titles.pop(next(iter(self._titles)))

    def title(self, report_id):
        return self._titles.get(report_id)
