"""Config flow för SkiStar-integrationen."""
from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry, ConfigFlow, OptionsFlow
from homeassistant.core import callback
from homeassistant.data_entry_flow import FlowResult

from .const import (
    CONF_RESORT,
    CONF_SCAN_INTERVAL,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    RESORT_OPTIONS,
)

_LOGGER = logging.getLogger(__name__)

_MIN_INTERVAL = 1
_MAX_INTERVAL = 60


def _schema(defaults: dict[str, Any] | None = None) -> vol.Schema:
    defaults = defaults or {}
    return vol.Schema(
        {
            vol.Required(
                CONF_RESORT,
                default=defaults.get(CONF_RESORT, next(iter(RESORT_OPTIONS))),
            ): vol.In(RESORT_OPTIONS),
            vol.Optional(
                CONF_SCAN_INTERVAL,
                default=defaults.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
            ): vol.All(int, vol.Range(min=_MIN_INTERVAL, max=_MAX_INTERVAL)),
        }
    )


class SkiStarConfigFlow(ConfigFlow, domain=DOMAIN):
    """Hanterar det initiala konfigurationsflödet."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        if user_input is not None:
            resort_key = user_input[CONF_RESORT]
            await self.async_set_unique_id(resort_key)
            self._abort_if_unique_id_configured()
            return self.async_create_entry(
                title=f"SkiStar – {RESORT_OPTIONS[resort_key]}",
                data=user_input,
            )

        return self.async_show_form(
            step_id="user",
            data_schema=_schema(),
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return SkiStarOptionsFlow(config_entry)


class SkiStarOptionsFlow(OptionsFlow):
    """Hanterar omval av polling-intervall utan att ta bort integrationen."""

    def __init__(self, config_entry: ConfigEntry) -> None:
        self._config_entry = config_entry

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)

        current = {**self._config_entry.data, **self._config_entry.options}
        return self.async_show_form(
            step_id="init",
            data_schema=_schema(current),
        )
