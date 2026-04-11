"""Kamera-plattform för SkiStar-integrationen.

En Camera-entitet per kamera i coordinator.data["cameras"].
Kameradata är en dict keyed på cam_id (str):
    {"77": {"name": "Stjärntorget", "image_url": "https://…", "cam_id": 77}, …}

async_camera_image hämtar snapshot med Referer-header så att
LpvImageService/WebcamImage-endpointen accepterar begäran.
"""
from __future__ import annotations

import logging
from typing import Any

import aiohttp
from homeassistant.components.camera import Camera
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import ATTRIBUTION, DOMAIN, KEY_CAMERAS, SKISTAR_RESORTS
from .coordinator import SkiStarCoordinator

_LOGGER = logging.getLogger(__name__)

_IMAGE_HEADERS = {
    "Referer": "https://www.skistar.com/",
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": "image/webp,image/apng,image/*,*/*;q=0.8",
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: SkiStarCoordinator = hass.data[DOMAIN][entry.entry_id]
    known_cam_ids: set[str] = set()

    def _add_new_cameras() -> None:
        cameras: dict[str, Any] = (coordinator.data or {}).get(KEY_CAMERAS, {})
        new = []
        for cam_id_str, cam in cameras.items():
            if cam_id_str not in known_cam_ids:
                known_cam_ids.add(cam_id_str)
                new.append(SkiStarCamera(coordinator, cam_id_str, cam))
        if new:
            async_add_entities(new)

    _add_new_cameras()
    entry.async_on_unload(coordinator.async_add_listener(_add_new_cameras))


class SkiStarCamera(CoordinatorEntity[SkiStarCoordinator], Camera):
    """Representation av en SkiStar-webbkamera."""

    _attr_attribution = ATTRIBUTION
    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: SkiStarCoordinator,
        cam_id_str: str,
        cam: dict[str, Any],
    ) -> None:
        CoordinatorEntity.__init__(self, coordinator)
        Camera.__init__(self)

        self._cam_id_str = cam_id_str
        resort_cfg = SKISTAR_RESORTS[coordinator.resort_key]

        self._attr_name      = cam.get("name") or f"Camera {cam_id_str}"
        self._attr_unique_id = f"{DOMAIN}_{coordinator.resort_key}_camera_{cam_id_str}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, coordinator.resort_key)},
            name=f"SkiStar {resort_cfg['name']}",
            manufacturer="SkiStar AB",
            model="Cloud polling",
            configuration_url=(
                f"https://www.skistar.com/en/ski-destinations/{resort_cfg['slug']}/"
            ),
        )

    # ------------------------------------------------------------------
    # Camera API
    # ------------------------------------------------------------------

    async def async_camera_image(
        self, width: int | None = None, height: int | None = None
    ) -> bytes | None:
        """Returnera aktuell snapshot-bild med korrekt Referer-header."""
        image_url = self._current_image_url()
        if not image_url:
            return None

        session = async_get_clientsession(self.hass)
        try:
            async with session.get(
                image_url,
                headers=_IMAGE_HEADERS,
                timeout=aiohttp.ClientTimeout(total=10),
            ) as r:
                if r.status == 200:
                    return await r.read()
                _LOGGER.debug(
                    "Kamerabild %s: HTTP %s", image_url, r.status
                )
        except Exception as exc:  # pylint: disable=broad-except
            _LOGGER.warning("Kamerabild kunde inte hämtas från %s: %s", image_url, exc)

        return None

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _current_cam_data(self) -> dict[str, Any]:
        return (
            (self.coordinator.data or {})
            .get(KEY_CAMERAS, {})
            .get(self._cam_id_str, {})
        )

    def _current_image_url(self) -> str | None:
        return self._current_cam_data().get("image_url")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        d = self._current_cam_data()
        return {
            "cam_id":    d.get("cam_id"),
            "image_url": d.get("image_url"),
        }
