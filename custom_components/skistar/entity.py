"""Gemensam basklass för SkiStar-entiteter."""
from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import ATTRIBUTION, DOMAIN
from .coordinator import SkiStarCoordinator


class SkiStarEntity(CoordinatorEntity[SkiStarCoordinator]):
    """Basklass: attribution, enhetsinfo och ett device per resort."""

    _attr_attribution = ATTRIBUTION
    _attr_has_entity_name = True

    def __init__(self, coordinator: SkiStarCoordinator) -> None:
        super().__init__(coordinator)
        resort_cfg = coordinator.resort_cfg
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, coordinator.resort_key)},
            name=f"SkiStar {resort_cfg['name']}",
            manufacturer="SkiStar AB",
            model="Cloud polling",
            configuration_url=(
                f"https://www.skistar.com/en/ski-destinations/{resort_cfg['slug']}/"
            ),
        )
