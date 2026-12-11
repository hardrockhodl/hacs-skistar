"""Minimala Home Assistant-stubbar så testerna kan köras utan HA installerat."""
from __future__ import annotations

import sys
import types
from typing import Any
from unittest.mock import MagicMock


class _DataUpdateCoordinator:
    def __init__(self, hass, logger, *, name, update_interval):
        self.hass            = hass
        self.logger          = logger
        self.name            = name
        self.update_interval = update_interval
        self.data: dict[str, Any] | None = None

    def __class_getitem__(cls, _item):
        return cls

    async def async_config_entry_first_refresh(self):
        self.data = await self._async_update_data()

    async def async_shutdown(self):
        pass

    async def _async_update_data(self):
        raise NotImplementedError


class _UpdateFailed(Exception):
    pass


class _ConfigEntry:
    def __class_getitem__(cls, _item):
        return cls


def _stub(name: str, **attrs: Any) -> None:
    module = types.ModuleType(name)
    for key, value in attrs.items():
        setattr(module, key, value)
    sys.modules.setdefault(name, module)


_stub("homeassistant")
_stub("homeassistant.config_entries", ConfigEntry=_ConfigEntry)
_stub("homeassistant.core", HomeAssistant=object, callback=lambda func: func)
_stub("homeassistant.helpers")
_stub(
    "homeassistant.helpers.aiohttp_client",
    async_get_clientsession=lambda hass, *a, **kw: MagicMock(name="session"),
)
_stub(
    "homeassistant.helpers.update_coordinator",
    DataUpdateCoordinator=_DataUpdateCoordinator,
    UpdateFailed=_UpdateFailed,
)
