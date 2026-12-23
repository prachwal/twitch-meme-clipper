from __future__ import annotations

import logging
import os

import keyring
from keyring.errors import PasswordDeleteError
from PySide6.QtCore import QSettings

logger = logging.getLogger(__name__)

SERVICE_NAME = "TwitchMemeClipper"

KEY_OPENROUTER_API_KEY = "openrouter_api_key"
KEY_TWITCH_CLIENT_SECRET = "twitch_client_secret"
KEY_TWITCH_ACCESS_TOKEN = "twitch_access_token"
KEY_TWITCH_REFRESH_TOKEN = "twitch_refresh_token"

SECRET_KEYS = (
    KEY_OPENROUTER_API_KEY,
    KEY_TWITCH_CLIENT_SECRET,
    KEY_TWITCH_ACCESS_TOKEN,
    KEY_TWITCH_REFRESH_TOKEN,
)


def _use_keyring() -> bool:
    """Allow disabling OS keyring in headless/unit tests via env var if desired."""
    return os.environ.get("MEMECLIP_DISABLE_KEYRING", "").strip() not in ("1", "true", "yes")


def get_secret(key: str, default: str = "") -> str:
    """Retrieve a secret from the OS keyring, returning default if unavailable or unset."""
    if not _use_keyring():
        return default
    try:
        val = keyring.get_password(SERVICE_NAME, key)
        return val if val is not None else default
    except Exception as exc:  # noqa: BLE001
        logger.warning("Keyring read failed for %s: %s", key, exc)
        return default


def set_secret(key: str, value: str) -> bool:
    """Store (or delete when empty) a secret in the OS keyring. Returns True on success."""
    if not _use_keyring():
        return False
    try:
        if value:
            keyring.set_password(SERVICE_NAME, key, value)
        else:
            delete_secret(key)
        return True
    except Exception as exc:  # noqa: BLE001
        logger.warning("Keyring write failed for %s: %s", key, exc)
        return False


def delete_secret(key: str) -> None:
    """Delete a secret from the OS keyring if present."""
    if not _use_keyring():
        return
    try:
        keyring.delete_password(SERVICE_NAME, key)
    except PasswordDeleteError:
        pass
    except Exception as exc:  # noqa: BLE001
        logger.warning("Keyring delete failed for %s: %s", key, exc)


def migrate_qsettings_secrets(settings: QSettings | None = None) -> dict[str, bool]:
    """Migrate plaintext secrets from QSettings into OS Keyring and remove them from QSettings."""
    cfg = settings if settings is not None else QSettings("TwitchMemeClipper", "App")
    results: dict[str, bool] = {}
    removed_any = False

    for key in SECRET_KEYS:
        raw = cfg.value(key, "")
        val = str(raw).strip() if raw else ""
        if not val:
            continue
        stored = set_secret(key, val)
        results[key] = stored
        if stored:
            cfg.remove(key)
            removed_any = True
            logger.info("Migrated secret '%s' from QSettings to OS Keyring", key)
        else:
            logger.warning("Could not migrate '%s' to OS Keyring; keeping in QSettings", key)

    if removed_any:
        cfg.sync()
    return results
