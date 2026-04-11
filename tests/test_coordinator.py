"""Tester för SkiStarCoordinator – gather-logik och fallback."""
from __future__ import annotations

import sys
import types
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

# ---------------------------------------------------------------------------
# Minimala HA-stubbar så vi kan importera koordinatorn utan full installation
# ---------------------------------------------------------------------------

_HA_STUBS: dict[str, types.ModuleType] = {}
for _name in (
    "homeassistant",
    "homeassistant.core",
    "homeassistant.helpers",
    "homeassistant.helpers.update_coordinator",
):
    _HA_STUBS[_name] = types.ModuleType(_name)


class _DataUpdateCoordinator:
    def __init__(self, hass, logger, *, name, update_interval):
        self.hass            = hass
        self.logger          = logger
        self.name            = name
        self.update_interval = update_interval
        self.data: dict[str, Any] | None = None

    async def async_config_entry_first_refresh(self):
        self.data = await self._async_update_data()

    async def async_shutdown(self):
        pass

    async def _async_update_data(self):
        raise NotImplementedError


class _UpdateFailed(Exception):
    pass


_HA_STUBS["homeassistant.helpers.update_coordinator"].DataUpdateCoordinator = (
    _DataUpdateCoordinator
)
_HA_STUBS["homeassistant.helpers.update_coordinator"].UpdateFailed = _UpdateFailed

for _mod_name, _mod in _HA_STUBS.items():
    sys.modules.setdefault(_mod_name, _mod)

from custom_components.skistar.const import KEY_CAMERAS, KEY_LIFTS, KEY_SLOPES, KEY_WEATHER  # noqa: E402
from custom_components.skistar.coordinator import SkiStarCoordinator  # noqa: E402

# ---------------------------------------------------------------------------
# Testdata
# ---------------------------------------------------------------------------

FAKE_WEATHER = {
    "areby_topp": {
        "area_name": "Åre by", "position": "topp",
        "temperature": -5.0, "feels_like": -12.0,
        "wind_speed": 14.0, "wind_gust": 16.0,
    }
}
FAKE_LIFTS = {
    "lifts": [{"name": "Kabinbanan", "status": "open", "type": "gondola"}],
    "lifts_open": 1, "lifts_closed": 0, "lifts_total": 1,
}
FAKE_SLOPES = {
    "slopes": [{"name": "Röd 1", "status": "open", "difficulty": "advanced"}],
    "slopes_open": 1, "slopes_closed": 0, "slopes_total": 1,
}
FAKE_CAMERAS = {
    "77": {"name": "Stjärntorget", "image_url": "https://example.com/cam.jpg", "cam_id": 77}
}

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture()
def coordinator() -> SkiStarCoordinator:
    hass  = MagicMock()
    coord = SkiStarCoordinator(hass, resort_key="are", scan_interval=10)
    coord._session = MagicMock()
    return coord

# ---------------------------------------------------------------------------
# Tester
# ---------------------------------------------------------------------------

class TestAsyncUpdateData:

    @pytest.mark.asyncio
    async def test_all_scrapers_succeed(self, coordinator):
        """När alla scrapers returnerar data finns alla fyra nycklar."""
        with _patch_all(FAKE_WEATHER, FAKE_LIFTS, FAKE_SLOPES, FAKE_CAMERAS):
            data = await coordinator._async_update_data()

        assert data[KEY_WEATHER]["areby_topp"]["temperature"] == -5.0
        assert data[KEY_LIFTS]["lifts_open"] == 1
        assert data[KEY_SLOPES]["slopes_open"] == 1
        assert "77" in data[KEY_CAMERAS]

    @pytest.mark.asyncio
    async def test_partial_failure_uses_previous(self, coordinator):
        """Tomt svar från weather → föregående värde återanvänds."""
        coordinator.data = {
            KEY_WEATHER: FAKE_WEATHER,
            KEY_LIFTS:   FAKE_LIFTS,
            KEY_SLOPES:  FAKE_SLOPES,
            KEY_CAMERAS: FAKE_CAMERAS,
        }
        with _patch_all({}, FAKE_LIFTS, FAKE_SLOPES, FAKE_CAMERAS):
            data = await coordinator._async_update_data()

        # Weather ska vara från föregående omgång
        assert data[KEY_WEATHER]["areby_topp"]["temperature"] == -5.0
        assert data[KEY_LIFTS]["lifts_open"] == 1

    @pytest.mark.asyncio
    async def test_all_empty_raises_update_failed(self, coordinator):
        """Alla scrapers tomma utan earlier data → UpdateFailed."""
        coordinator.data = None
        with _patch_all({}, {}, {}, {}):
            with pytest.raises(_UpdateFailed):
                await coordinator._async_update_data()

    @pytest.mark.asyncio
    async def test_scrapers_run_concurrently(self, coordinator):
        """asyncio.gather anropas exakt en gång med fyra coroutines."""
        gather_args: list[tuple] = []

        async def fake_gather(*coros, **_kw):
            gather_args.append(coros)
            return (FAKE_WEATHER, FAKE_LIFTS, FAKE_SLOPES, FAKE_CAMERAS)

        with _patch_all(FAKE_WEATHER, FAKE_LIFTS, FAKE_SLOPES, FAKE_CAMERAS), \
             patch("custom_components.skistar.coordinator.asyncio.gather", side_effect=fake_gather):
            await coordinator._async_update_data()

        assert len(gather_args) == 1
        assert len(gather_args[0]) == 4


# ---------------------------------------------------------------------------
# Hjälpfunktion
# ---------------------------------------------------------------------------

def _patch_all(weather, lifts, slopes, cameras):
    """Patchar alla fyra scraper.fetch()-metoder på en gång."""
    return (
        patch("custom_components.skistar.coordinator.WeatherScraper.fetch",  new_callable=AsyncMock, return_value=weather).__enter__,
        # Använder context manager-stack via contextlib.ExitStack i testerna
    )


# Enklare inline-variant utan hjälpfunktionsstack:
from contextlib import ExitStack  # noqa: E402


def _patch_all(weather, lifts, slopes, cameras):  # type: ignore[no-redef]
    stack = ExitStack()

    def _enter():
        stack.enter_context(patch(
            "custom_components.skistar.coordinator.WeatherScraper.fetch",
            new_callable=AsyncMock, return_value=weather,
        ))
        stack.enter_context(patch(
            "custom_components.skistar.coordinator.LiftScraper.fetch",
            new_callable=AsyncMock, return_value=lifts,
        ))
        stack.enter_context(patch(
            "custom_components.skistar.coordinator.SlopesScraper.fetch",
            new_callable=AsyncMock, return_value=slopes,
        ))
        stack.enter_context(patch(
            "custom_components.skistar.coordinator.CamerasScraper.fetch",
            new_callable=AsyncMock, return_value=cameras,
        ))
        return stack

    class _CM:
        def __enter__(self): return _enter()
        def __exit__(self, *a): stack.__exit__(*a)

    return _CM()
