"""Tester för SkiStarCoordinator – gather-logik, fallback och maxålder."""
from __future__ import annotations

from contextlib import ExitStack, contextmanager
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.helpers.update_coordinator import UpdateFailed

from custom_components.skistar.const import (
    KEY_CAMERAS,
    KEY_LIFTS,
    KEY_SLOPES,
    KEY_SNOW,
    KEY_WEATHER,
    MAX_STALE_UPDATES,
)
from custom_components.skistar.coordinator import SkiStarCoordinator

# ---------------------------------------------------------------------------
# Testdata
# ---------------------------------------------------------------------------

FAKE_WEATHER = {
    "areby_topp": {
        "area_name": "Åre by", "position": "topp",
        "temperature": -5.0, "feels_like": -12.0,
        "wind_speed": 14.0, "wind_gust_ms": 16.0,
    }
}
FAKE_LIFTS = {
    "lifts": [{"name": "are_by_a29_kabinbanan", "status": "open", "lift_type": "gondola"}],
    "lifts_open": 1, "lifts_closed": 0, "lifts_total": 1,
}
FAKE_SLOPES = {
    "slopes": [{"name": "are_by_1_roda", "status": "open", "difficulty": "red"}],
    "slopes_open": 1, "slopes_closed": 0, "slopes_total": 1,
}
FAKE_SNOW = {
    "areby": {"area_name": "Åre by", "depth_cm": 54, "last_24h_cm": 0, "last_72h_cm": 2}
}
FAKE_CAMERAS = {
    "77": {"name": "Stjärntorget", "image_url": "https://example.com/cam.jpg", "cam_id": 77}
}
_UNSET = object()

# ---------------------------------------------------------------------------
# Hjälpare
# ---------------------------------------------------------------------------

def _make(resort_key: str = "are") -> SkiStarCoordinator:
    return SkiStarCoordinator(MagicMock(), resort_key=resort_key, scan_interval=10)


@contextmanager
def _patch_scrapers(
    weather=_UNSET, lifts=_UNSET, slopes=_UNSET, snow=_UNSET, cameras=_UNSET
):
    """Patchar alla scraper.fetch()-metoder. Ej angivna källor ger sin FAKE-data.

    Ger en dict med mockarna så testerna kan kontrollera anropen.
    """
    weather = FAKE_WEATHER if weather is _UNSET else weather
    lifts   = FAKE_LIFTS   if lifts   is _UNSET else lifts
    slopes  = FAKE_SLOPES  if slopes  is _UNSET else slopes
    snow    = FAKE_SNOW    if snow    is _UNSET else snow
    cameras = FAKE_CAMERAS if cameras is _UNSET else cameras

    returns = {
        "WeatherScraper":     weather,
        "LiftsSlopesScraper": {KEY_LIFTS: lifts, KEY_SLOPES: slopes},
        "SnowScraper":        snow,
        "CamerasScraper":     cameras,
    }
    with ExitStack() as stack:
        mocks = {}
        for cls_name, value in returns.items():
            kwargs = (
                {"side_effect": value} if isinstance(value, Exception)
                else {"return_value": value}
            )
            mocks[cls_name] = stack.enter_context(patch(
                f"custom_components.skistar.coordinator.{cls_name}.fetch",
                new_callable=AsyncMock, **kwargs,
            ))
        yield mocks


async def _refresh(coordinator: SkiStarCoordinator) -> dict:
    """Emulerar en lyckad DataUpdateCoordinator-uppdatering."""
    coordinator.data = await coordinator._async_update_data()
    return coordinator.data

# ---------------------------------------------------------------------------
# Tester
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_all_scrapers_succeed():
    """När alla scrapers returnerar data finns alla fem nycklar."""
    coordinator = _make()
    with _patch_scrapers() as mocks:
        data = await coordinator._async_update_data()

    assert data[KEY_WEATHER]["areby_topp"]["temperature"] == -5.0
    assert data[KEY_LIFTS]["lifts_open"] == 1
    assert data[KEY_SLOPES]["slopes_open"] == 1
    assert data[KEY_SNOW]["areby"]["depth_cm"] == 54
    assert "77" in data[KEY_CAMERAS]
    for mock in mocks.values():
        mock.assert_awaited_once()


@pytest.mark.asyncio
async def test_partial_failure_uses_previous():
    """Tomt svar från weather → föregående värde återanvänds."""
    coordinator = _make()
    with _patch_scrapers():
        await _refresh(coordinator)
    with _patch_scrapers(weather={}):
        data = await _refresh(coordinator)

    assert data[KEY_WEATHER] == FAKE_WEATHER
    assert data[KEY_LIFTS]["lifts_open"] == 1


@pytest.mark.asyncio
async def test_scraper_exception_is_treated_as_empty():
    """En scraper som kastar får inte fälla hela uppdateringen."""
    coordinator = _make()
    with _patch_scrapers():
        await _refresh(coordinator)
    with _patch_scrapers(snow=RuntimeError("boom")):
        data = await _refresh(coordinator)

    assert data[KEY_SNOW] == FAKE_SNOW          # återanvänd
    assert data[KEY_WEATHER] == FAKE_WEATHER    # färsk


@pytest.mark.asyncio
async def test_stale_data_expires():
    """Gammal data återanvänds högst MAX_STALE_UPDATES gånger, sedan töms den."""
    coordinator = _make()
    with _patch_scrapers():
        await _refresh(coordinator)

    with _patch_scrapers(lifts={}, slopes={}):
        for _ in range(MAX_STALE_UPDATES):
            data = await _refresh(coordinator)
            assert data[KEY_LIFTS] == FAKE_LIFTS
            assert data[KEY_SLOPES] == FAKE_SLOPES

        data = await _refresh(coordinator)
        assert data[KEY_LIFTS] == {}
        assert data[KEY_SLOPES] == {}
        assert data[KEY_WEATHER] == FAKE_WEATHER   # övriga källor opåverkade

        # Förblir tom tills källan svarar igen
        data = await _refresh(coordinator)
        assert data[KEY_LIFTS] == {}


@pytest.mark.asyncio
async def test_stale_counter_resets_on_fresh_data():
    """Ett lyckat svar nollställer räknaren."""
    coordinator = _make()
    with _patch_scrapers():
        await _refresh(coordinator)

    for _ in range(3):
        with _patch_scrapers(weather={}):
            for _ in range(MAX_STALE_UPDATES):
                data = await _refresh(coordinator)
                assert data[KEY_WEATHER] == FAKE_WEATHER
        with _patch_scrapers():
            await _refresh(coordinator)


@pytest.mark.asyncio
async def test_all_empty_raises_update_failed():
    """Alla scrapers tomma utan tidigare data → UpdateFailed."""
    coordinator = _make()
    with _patch_scrapers({}, {}, {}, {}, {}):
        with pytest.raises(UpdateFailed):
            await coordinator._async_update_data()


@pytest.mark.asyncio
async def test_camera_only_resort_skips_other_scrapers():
    """En ort utan weather_areas kör bara kamerascrapern."""
    coordinator = _make("hammarbybacken")
    with _patch_scrapers() as mocks:
        data = await coordinator._async_update_data()

    mocks["CamerasScraper"].assert_awaited_once()
    for name in ("WeatherScraper", "LiftsSlopesScraper", "SnowScraper"):
        mocks[name].assert_not_awaited()
    assert data[KEY_CAMERAS] == FAKE_CAMERAS
    assert data[KEY_WEATHER] == data[KEY_LIFTS] == data[KEY_SLOPES] == data[KEY_SNOW] == {}
