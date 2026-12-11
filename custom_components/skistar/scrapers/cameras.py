"""Kamera-scraper – bekräftade endpoints (2026-04-11).

Flöde:
  1. GET {webcam_base}WebCamList/
     CSS: .fn-lpv-webcam__load-camera  (eller [data-webcam-id])
     Attribut: data-webcam-id, data-webcam-name, data-webcam-page-url

  2. För varje kamera (parallellt): GET {webcam_base}WebCam/?webcamId={cam_id}&areaId={area_id}
     CSS: .fn-lpv-image-data-holder[data-range-mapper-value="0"]
     Attribut: data-image-url  → direktlänk till aktuell bild
               data-camera-time → tidsstämpel

Returstruktur:
    {
        "77": {"name": "Stjärntorget", "image_url": "https://…", "cam_id": 77},
        …
    }
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any

from ..const import WEBCAM_IMAGE_URL, WEBCAM_LIST_URL
from .base import BaseScraper, make_soup

_LOGGER = logging.getLogger(__name__)


def _parse_camera_list(html: str) -> dict[int, str | None]:
    """Parsa kameralistan till {cam_id: namn}.  Körs i executorn.

    Samma kamera kan förekomma i flera element; det sista elementets namn
    gäller, men kameran listas bara en gång.
    """
    soup = make_soup(html)
    cameras: dict[int, str | None] = {}
    for btn in soup.select(".fn-lpv-webcam__load-camera, [data-webcam-id]"):
        cam_id_str = btn.get("data-webcam-id")
        if not cam_id_str:
            continue
        try:
            cam_id = int(cam_id_str)
        except ValueError:
            continue
        cameras[cam_id] = btn.get("data-webcam-name") or btn.get_text(strip=True) or None
    return cameras


def _parse_camera_image(html: str) -> str | None:
    """Plocka ut bild-URL:en ur en kamerasida.  Körs i executorn."""
    soup = make_soup(html)
    holder = soup.select_one('.fn-lpv-image-data-holder[data-range-mapper-value="0"]')
    if holder:
        return holder.get("data-image-url") or None
    # Fallback: <img class="fn-lpv-webcam__image">
    img_el = soup.select_one("img.fn-lpv-webcam__image")
    if img_el:
        return img_el.get("src") or None
    return None


class CamerasScraper(BaseScraper):
    """Hämtar snapshot-URL för varje kamera."""

    async def fetch(self) -> dict[str, Any]:
        base      = self._resort["webcam_base_url"]
        area_id   = self._resort["area_id"]
        known_cams: dict[int, str] = self._resort.get("cameras", {})

        # ── Steg 1: hämta kameralistan ──────────────────────────────────
        try:
            cameras = await self._fetch_parsed(
                WEBCAM_LIST_URL.format(webcam_base=base), _parse_camera_list
            )
        except Exception as exc:  # noqa: BLE001
            _LOGGER.warning("CameraList %s: %s – faller tillbaka på kända kameror", base, exc)
            cameras = {}

        if not cameras:
            # Fallback: returnera kända kameror utan bild-URL
            return {
                str(cam_id): {"name": cam_name, "image_url": None, "cam_id": cam_id}
                for cam_id, cam_name in known_cams.items()
            }

        # ── Steg 2: hämta bild-URL för varje kamera parallellt ─────────
        image_urls = await asyncio.gather(
            *(self._fetch_image_url(base, cam_id, area_id) for cam_id in cameras)
        )

        result: dict[str, Any] = {
            str(cam_id): {
                "name":      cam_name or known_cams.get(cam_id, f"Camera {cam_id}"),
                "image_url": image_url,
                "cam_id":    cam_id,
            }
            for (cam_id, cam_name), image_url in zip(cameras.items(), image_urls)
        }

        _LOGGER.debug("CamerasScraper: %d kameror för %s", len(result), area_id)
        return result

    async def _fetch_image_url(self, base: str, cam_id: int, area_id: str) -> str | None:
        url = WEBCAM_IMAGE_URL.format(webcam_base=base, cam_id=cam_id, area_id=area_id)
        try:
            return await self._fetch_parsed(url, _parse_camera_image)
        except Exception as exc:  # noqa: BLE001
            _LOGGER.debug("Kamerabild %s/%s: %s", area_id, cam_id, exc)
            return None
