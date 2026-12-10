"""Asset fetcher: download files over HTTP, cache them and unpack archives."""

import queue
import smtplib
import zipfile
from collections import OrderedDict, deque
from functools import lru_cache
from socket import create_connection
from urllib.request import urlopen

CONNECT_TIMEOUT = 3
READ_TIMEOUT = 20
SMTP_TIMEOUT = 10
MAX_CACHED = 64
RECENT_DOWNLOADS = 25


@lru_cache(maxsize=MAX_CACHED)
def asset_kind(name):
    """File kind from the name's extension, such as 'png' for 'logo.png'."""
    return name.rpartition(".")[2].lower()


def reachable(host, port=443):
    """True when a TCP connection opens within CONNECT_TIMEOUT seconds."""
    try:
        connection = create_connection((host, port), timeout=CONNECT_TIMEOUT)
    except OSError:
        return False
    connection.close()
    return True


def fetch(url, max_bytes=5_000_000):
    """Body of `url`, at most `max_bytes` long; gives up after READ_TIMEOUT seconds."""
    with urlopen(url, timeout=READ_TIMEOUT) as response:
        return response.read(max_bytes)


def save(target, payload):
    """Write bytes to the path `target` and return how many were written."""
    with target.open("wb") as handle:
        handle.write(payload)
    return len(payload)


def unpack(archive_path, directory):
    """Extract a zip archive into `directory` and return the member names."""
    with zipfile.ZipFile(archive_path) as archive:
        names = archive.namelist()
        archive.extractall(directory)
    return names


def mail_report(host, sender, recipient, text):
    """Send one e-mail with the fetch report; gives up after SMTP_TIMEOUT seconds."""
    with smtplib.SMTP(host, timeout=SMTP_TIMEOUT) as server:
        server.sendmail(sender, [recipient], text)


class AssetCache:
    """Fetched assets by url; the oldest entries leave once MAX_CACHED is passed."""

    def __init__(self):
        self._assets = OrderedDict()
        self.recent = deque(maxlen=RECENT_DOWNLOADS)
        self.waiting = queue.Queue(maxsize=MAX_CACHED)

    def store(self, url, payload):
        """Cache an asset, evicting the oldest one when the cache is over its limit."""
        self._assets[url] = payload
        self.recent.append(url)
        if len(self._assets) > MAX_CACHED:
            self._assets.popitem(last=False)

    def lookup(self, url):
        """The cached bytes for `url`, or None."""
        return self._assets.get(url)
