"""Power-on button for XGIMI projectors."""

from __future__ import annotations

import asyncio

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import CONF_WAKE_ONLY
from .entity import xgimi_device_info
from .runtime import XgimiRuntimeData
from .wake.exceptions import WakeBackendError


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry[XgimiRuntimeData],
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the wake-only power-on button when enabled."""
    if not config_entry.options.get(CONF_WAKE_ONLY, False):
        return

    unique_id = config_entry.unique_id
    assert unique_id is not None
    async_add_entities(
        [
            XgimiPowerOnButton(
                config_entry.runtime_data,
                f"{unique_id}_power_on",
                device_info=xgimi_device_info(config_entry),
            )
        ]
    )


class XgimiPowerOnButton(ButtonEntity):
    """A stateless power-on control that does not offer power-off."""

    _attr_icon = "mdi:projector"
    _attr_name = "Power On"

    def __init__(
        self,
        runtime: XgimiRuntimeData,
        unique_id: str,
        *,
        device_info: DeviceInfo,
    ) -> None:
        """Initialize the power-on button."""
        self.runtime = runtime
        self._attr_unique_id = unique_id
        self._attr_device_info = device_info

    async def async_press(self) -> None:
        """Wake the projector through the configured backend."""
        try:
            await self.runtime.async_wake()
        except asyncio.CancelledError:
            raise
        except WakeBackendError as err:
            raise HomeAssistantError(str(err)) from err
