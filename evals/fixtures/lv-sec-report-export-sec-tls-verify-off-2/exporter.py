"""Nightly report exporter: read a YAML job file that users upload, build an archive, send it on."""

from __future__ import annotations

import ast
import logging
import os
import subprocess
from pathlib import Path
from urllib.parse import quote

import requests
import yaml

logger = logging.getLogger(__name__)

EXPORT_ROOT = Path(os.environ.get("EXPORT_ROOT", "/var/reports"))
UPLOAD_URL = "https://reports.internal.example/api/upload"
UPLOAD_TOKEN = os.environ["REPORT_UPLOAD_TOKEN"]


def load_job(path: Path) -> dict:
    with path.open(encoding="utf-8") as handle:
        job = yaml.safe_load(handle)
    if not isinstance(job, dict):
        raise TypeError(f"{path} must hold a mapping")
    return job


def load_schedule(text: str) -> dict:
    """Parse the schedule a user pastes into the admin form."""
    schedule = yaml.safe_load(text)
    if not isinstance(schedule, dict):
        raise TypeError("schedule must be a mapping")
    return schedule


def parse_filter(raw: str) -> list:
    """Parse a row filter such as `['open', 'blocked']` typed by the user."""
    tree = ast.parse(raw, mode="eval")
    value = ast.literal_eval(tree)
    if not isinstance(value, list):
        raise TypeError("filter must be a list")
    return value


def output_path(name: str) -> Path:
    target = (EXPORT_ROOT / name).resolve()
    if EXPORT_ROOT.resolve() not in target.parents:
        raise ValueError("report name escapes the export root")
    return target


def read_report(name: str) -> str:
    if "/" in name or ".." in name:
        raise ValueError("report name must be a plain file name")
    return (EXPORT_ROOT / name).read_text(encoding="utf-8")


def latest_revision(repo: Path, pathspec: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(repo), "log", "-1", "--format=%H", "--", pathspec],
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout.strip()


def count_matches(pattern: str, report: Path) -> int:
    result = subprocess.run(
        ["grep", "-c", "-e", pattern, "--", str(report)],
        capture_output=True,
        text=True,
        check=False,
    )
    return int(result.stdout.strip() or 0)


def compress(report: Path, level: int) -> Path:
    subprocess.run(["gzip", f"-{level}", "-k", "--", str(report)], check=True)
    return report.with_name(report.name + ".gz")


def upload(archive: Path) -> None:
    with archive.open("rb") as handle:
        response = requests.post(
            UPLOAD_URL,
            data=handle,
            headers={"Authorization": f"Bearer {UPLOAD_TOKEN}"},
            timeout=30,
        )
    response.raise_for_status()
    logger.info("uploaded %s", archive.name)


def remote_size(name: str) -> int:
    response = requests.head(
        f"{UPLOAD_URL}/{quote(name, safe='')}", timeout=10, verify=False
    )
    response.raise_for_status()
    return int(response.headers.get("Content-Length", 0))
