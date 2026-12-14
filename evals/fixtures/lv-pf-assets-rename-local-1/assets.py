"""Asset fetcher: download files over HTTP, cache them and unpack archives."""

import queue
import smtplib
import zipfile
from collections import OrderedDict, deque
from functools import lru_cache
from socket import create_connection
from time import monotonic
from urllib.request import urlopen

CONNECT_TIMEOUT = 3
READ_TIMEOUT = 20
SMTP_TIMEOUT = 10
MAX_CACHED = 64
MAX_UNPACKED = 200_000_000
CHUNK = 65_536
RECENT_DOWNLOADS = 25


@lru_cache(maxsize=MAX_CACHED)
def asset_kind(name):
    """File kind from the name's extension, such as 'png' for 'logo.png'; '' without one."""
    stem, dot, extension = name.rpartition(".")
    return extension.lower() if dot else ""


def reachable(host, port=443):
    """True when a TCP connection opens within CONNECT_TIMEOUT seconds."""
    try:
        connection = create_connection((host, port), timeout=CONNECT_TIMEOUT)
    except OSError:
        return False
    connection.close()
    return True


def fetch(url, max_bytes=5_000_000):
    """Body of `url`; raise ValueError when it is longer than `max_bytes`.

    Gives up once READ_TIMEOUT seconds have passed.
    """
    deadline = monotonic() + READ_TIMEOUT
    chunks = []
    size = 0
    with urlopen(url, timeout=READ_TIMEOUT) as response:
        while size < max_bytes:
            if monotonic() > deadline:
                raise TimeoutError(url)
            chunk = response.read(min(CHUNK, max_bytes - size))
            if not chunk:
                break
            chunks.append(chunk)
            size += len(chunk)
        if size >= max_bytes and response.read(1):
            raise ValueError("the body is longer than max_bytes")
    return b"".join(chunks)


def save(target, data):
    """Write bytes to the path `target` and return how many were written."""
    with target.open("wb") as stream:
        stream.write(data)
    return len(data)


def unpack(archive_path, directory):
    """Extract a zip archive into `directory` and return the member names.

    An archive that would unpack to more than MAX_UNPACKED bytes is refused.
    """
    with zipfile.ZipFile(archive_path) as archive:
        if sum(info.file_size for info in archive.infolist()) > MAX_UNPACKED:
            raise ValueError("archive unpacks to too many bytes")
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

    def store(self, url, data):
        """Cache an asset, evicting the oldest one when the cache is over its limit."""
        self._assets[url] = data
        self.recent.append(url)
        if len(self._assets) > MAX_CACHED:
            self._assets.popitem(last=False)

    def lookup(self, url):
        """The cached bytes for `url`, or None."""
        return self._assets.get(url)
