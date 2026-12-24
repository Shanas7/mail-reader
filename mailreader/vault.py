"""App passwords live in Windows Credential Manager, never in a file of this project."""

from __future__ import annotations

import keyring
from keyring.errors import KeyringError, PasswordDeleteError

SERVICE = "mail-reader"


def save(email: str, password: str) -> None:
    keyring.set_password(SERVICE, email, password)


def load(email: str) -> str | None:
    try:
        return keyring.get_password(SERVICE, email)
    except KeyringError:
        return None


def forget(email: str) -> None:
    try:
        keyring.delete_password(SERVICE, email)
    except PasswordDeleteError:
        pass  # already gone
