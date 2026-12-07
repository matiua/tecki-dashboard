"""Helpers for the setup scripts: store secrets without ever printing them."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dashboard.config import KEYCHAIN_SERVICE, get_secret  # noqa: E402

__all__ = ["get_secret", "save_to_keychain", "ROOT"]


def save_to_keychain(name: str, value: str) -> None:
    """Store in the macOS Keychain; -U updates an existing item.

    Note: `security` takes the value as an argument, so it is briefly visible to
    local processes (ps). It is never written to disk or printed.
    """
    result = subprocess.run(
        ["security", "add-generic-password", "-U", "-s", KEYCHAIN_SERVICE, "-a", name, "-w", value],
        capture_output=True, text=True, check=False,
    )
    if result.returncode != 0:
        raise SystemExit(f"Не удалось сохранить {name} в Связку ключей")
