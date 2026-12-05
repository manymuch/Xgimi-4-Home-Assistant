"""Monitor the configured remote for BLE token updates."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import UTC, datetime

from homeassistant.components.bluetooth import (
    BluetoothCallbackReplay,
    BluetoothScanningMode,
    async_register_callback,
)
from homeassistant.components.bluetooth.match import BluetoothCallbackMatcher
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_TOKEN
from homeassistant.core import HomeAssistant, callback

from .const import (
    CONF_REMOTE_MAC,
    MAX_MANUFACTURER_PAYLOAD_LENGTH,
    XGIMI_MANUFACTURER_ID,
)
from .wake.bluez import BlueZWakeBackend

_LOGGER = logging.getLogger(__name__)


class BLETokenMonitor:
    """Persist remote token updates and apply them to the local BLE backend."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        backend: BlueZWakeBackend,
        remote_mac: str,
    ) -> None:
        """Initialize the monitor."""
        self.hass = hass
        self.entry = entry
        self.backend = backend
        self.remote_mac = remote_mac.upper()
        self._unsub_callback: Callable[[], None] | None = None
        self._closed = False
        self.last_token_update: datetime | None = None

    def register_callback(self) -> None:
        """Register for advertisements from the configured remote."""
        self._unsub_callback = async_register_callback(
            self.hass,
            self._handle_advertisement,
            BluetoothCallbackMatcher(address=self.remote_mac),
            BluetoothScanningMode.PASSIVE,
            replay=BluetoothCallbackReplay.DISABLED,
        )
        _LOGGER.info("Monitoring BLE token updates from remote %s", self.remote_mac)

    @callback
    def _handle_advertisement(self, service_info, _change) -> None:
        """Handle advertisements on Home Assistant's event loop."""
        if self._closed or service_info.address.upper() != self.remote_mac:
            return
        manufacturer_data = service_info.manufacturer_data
        if not manufacturer_data or XGIMI_MANUFACTURER_ID not in manufacturer_data:
            return

        self._update_token(manufacturer_data[XGIMI_MANUFACTURER_ID].hex().lower())

    @callback
    def _update_token(self, token: str) -> None:
        """Persist a changed token and update the local advertisement."""
        if self._closed or token == self.entry.data.get(CONF_TOKEN, "").lower():
            return
        token_bytes = bytes.fromhex(token)
        if not token_bytes or len(token_bytes) > MAX_MANUFACTURER_PAYLOAD_LENGTH:
            _LOGGER.warning(
                "Ignoring invalid BLE token length from remote %s", self.remote_mac
            )
            return

        self.hass.config_entries.async_update_entry(
            self.entry,
            data={**self.entry.data, CONF_TOKEN: token},
        )
        self.backend.update_token(token)
        self.last_token_update = datetime.now(UTC)
        _LOGGER.info("Updated BLE token from remote %s", self.remote_mac)

    def close(self) -> None:
        """Unregister the Bluetooth callback."""
        self._closed = True
        if self._unsub_callback is not None:
            self._unsub_callback()
            self._unsub_callback = None
