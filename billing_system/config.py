"""Loads pricing configuration from an external JSON file.
"""
from __future__ import annotations

import json
from pathlib import Path


def load_pricing_config(path: str | Path) -> dict:
    with open(path, "r", encoding="utf-8") as config_file:
        return json.load(config_file)
