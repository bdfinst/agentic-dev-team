from pathlib import Path

import yaml

CONFIG_PATH = Path("config/pipeline.yaml")


def load() -> dict:
    return yaml.safe_load(CONFIG_PATH.read_text())
