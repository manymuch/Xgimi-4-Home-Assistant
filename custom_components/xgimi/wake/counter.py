"""Local wake counter storage, independent of the configured BLE token."""

from __future__ import annotations

import hashlib
import logging
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.storage import Store

from ..const import DOMAIN

_LOGGER = logging.getLogger(__name__)


def counter_store(hass: HomeAssistant, entry_id: str) -> Store[dict[str, Any]]:
    """Return this projector's private counter file."""
    return Store(
        hass, 1, f"{DOMAIN}.counter.{entry_id}", private=True, atomic_writes=True
    )


class WakeCounter:
    """Advance only after registration, under the backend's wake lock."""

    def __init__(self, store: Store[dict[str, Any]]) -> None:
        self._store = store
        self._next: int | None = None
        self._fingerprint: str | None = None

    async def async_payload(self, token: bytes) -> bytes:
        """Resume the next byte for this token, or start with its original seed."""
        fingerprint = hashlib.sha256(token).hexdigest()
        if self._next is None or self._fingerprint != fingerprint:
            try:
                saved = await self._store.async_load()
            except (HomeAssistantError, OSError, ValueError):
                _LOGGER.warning(
                    "Could not load the BLE counter, using the configured seed"
                )
                saved = None
            self._fingerprint = fingerprint
            self._next = token[0]
            if isinstance(saved, dict) and saved.get("fingerprint") == fingerprint:
                value = saved.get("next")
                if type(value) is int and 0 <= value <= 255:
                    self._next = value
        return bytes((self._next,)) + token[1:]

    async def async_advance(self) -> None:
        """Keep the live counter moving even if persistent storage is unavailable."""
        assert self._next is not None
        self._next = (self._next + 1) % 256
        try:
            await self._store.async_save(
                {"fingerprint": self._fingerprint, "next": self._next}
            )
        except (HomeAssistantError, OSError, ValueError):
            _LOGGER.warning("Could not save the BLE counter for the next restart")
