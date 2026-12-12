"""Runtime data for the XGIMI integration."""

from __future__ import annotations

import asyncio
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime

from homeassistant.core import HomeAssistant

from .const import WAKE_BACKEND_LOCAL, WAKE_RESULT_SUCCESS
from .pyxgimi import XgimiApi
from .repairs import async_clear_wake_repairs, async_set_wake_repair
from .wake.base import WakeBackend
from .wake.exceptions import WakeBackendClosedError, WakeBackendError


@dataclass(slots=True)
class XgimiRuntimeData:
    """Config-entry runtime state."""

    hass: HomeAssistant
    entry_id: str
    api: XgimiApi
    wake_backend: WakeBackend
    configured_wake_backend: str
    wake_button: str | None
    advertisement_duration: float
    scan_interval: int
    debug_logging: bool
    setup_wake_error: WakeBackendError | None = None
    last_wake_result: str | None = None
    last_successful_wake: datetime | None = None
    _wake_task: asyncio.Task[None] | None = field(default=None, init=False)
    _closed: bool = field(default=False, init=False)

    async def async_wake(self) -> None:
        """Join overlapping requests without queueing another transmission."""
        if self._closed:
            raise WakeBackendClosedError
        task = self._wake_task
        if task is None or task.done():
            task = self._wake_task = self.hass.async_create_task(
                self._async_dispatch_wake(), "XGIMI wake", eager_start=False
            )
        # A caller timing out must not cancel a wake shared with other callers.
        try:
            await asyncio.shield(task)
        finally:
            if task.done() and self._wake_task is task:
                self._wake_task = None

    async def _async_dispatch_wake(self) -> None:
        """Dispatch once and record the result once for all callers."""
        try:
            await self.wake_backend.async_wake()
        except asyncio.CancelledError:
            raise
        except WakeBackendClosedError:
            raise
        except WakeBackendError as err:
            self.record_wake_failure(err)
            raise
        except Exception as err:
            safe_error = WakeBackendError()
            self.record_wake_failure(safe_error)
            raise safe_error from err

        self.record_wake_success()

    async def async_close(self) -> None:
        """Stop the backend and drain any shared wake before unloading."""
        if self._closed:
            return
        self._closed = True
        with suppress(Exception):
            await self.wake_backend.async_close()
        if self._wake_task is not None:
            await asyncio.gather(self._wake_task, return_exceptions=True)

    def record_wake_success(self) -> None:
        """Record a successful wake and clear local Bluetooth repairs."""
        self.api.mark_wake_successful()
        self.setup_wake_error = None
        self.last_wake_result = WAKE_RESULT_SUCCESS
        self.last_successful_wake = datetime.now(UTC)
        if self.configured_wake_backend == WAKE_BACKEND_LOCAL:
            async_clear_wake_repairs(self.hass, self.entry_id)

    def record_wake_failure(self, error: WakeBackendError) -> None:
        """Record a wake failure and repair only local Bluetooth problems."""
        self.last_wake_result = error.error_code
        if self.configured_wake_backend == WAKE_BACKEND_LOCAL:
            async_set_wake_repair(self.hass, self.entry_id, error)
