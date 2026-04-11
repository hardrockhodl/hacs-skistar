"""Kamera-scraper – bekräftade endpoints (2026-04-11).

Flöde:
  1. GET {webcam_base}WebCamList/
     CSS: .fn-lpv-webcam__load-camera  (eller [data-webcam-id])
     Attribut: data-webcam-id, data-webcam-name, data-webcam-page-url

  2. För varje kamera: GET {page_url}/WebCam/?webcamId={cam_id}&areaId={area_id}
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

import logging
from typing import Any

from ..const import WEBCAM_IMAGE_URL, WEBCAM_LIST_URL
from .base import BaseScraper

_LOGGER = logging.getLogger(__name__)


class CamerasScraper(BaseScraper):
    """Hämtar snapshot-URL för varje kamera."""

    async def fetch(self) -> dict[str, Any]:
        result: dict[str, Any] = {}
        base      = self._resort["webcam_base_url"]
        area_id   = self._resort["area_id"]
        known_cams: dict[int, str] = self._resort.get("cameras", {})

        # ── Steg 1: hämta kameralistan ──────────────────────────────────
        try:
            list_url = WEBCAM_LIST_URL.format(webcam_base=base)
            soup     = await self._fetch_html(list_url)
            buttons  = soup.select(".fn-lpv-webcam__load-camera, [data-webcam-id]")
        except Exception as exc:
            _LOGGER.warning("CameraList %s: %s – faller tillbaka på kända kameror", base, exc)
            buttons = []

        if not buttons:
            # Fallback: returnera kända kameror utan bild-URL
            for cam_id, cam_name in known_cams.items():
                result[str(cam_id)] = {
                    "name": cam_name,
                    "image_url": None,
                    "cam_id": cam_id,
                }
            return result

        # ── Steg 2: hämta bild-URL för varje kamera ────────────────────
        for btn in buttons:
            cam_id_str = btn.get("data-webcam-id")
            if not cam_id_str:
                continue
            try:
                cam_id = int(cam_id_str)
            except ValueError:
                continue

            cam_name = (
                btn.get("data-webcam-name")
                or btn.get_text(strip=True)
                or known_cams.get(cam_id, f"Camera {cam_id}")
            )
            page_url = btn.get("data-webcam-page-url") or base

            image_url: str | None = None
            try:
                img_page_url = WEBCAM_IMAGE_URL.format(
                    webcam_base=page_url.rstrip("/") + "/",
                    cam_id=cam_id,
                    area_id=area_id,
                )
                s = await self._fetch_html(img_page_url)
                holder = s.select_one(
                    '.fn-lpv-image-data-holder[data-range-mapper-value="0"]'
                )
                if holder:
                    image_url = holder.get("data-image-url") or None
                else:
                    # Fallback: <img class="fn-lpv-webcam__image">
                    img_el = s.select_one("img.fn-lpv-webcam__image")
                    if img_el:
                        image_url = img_el.get("src") or None
            except Exception as exc:
                _LOGGER.debug("Kamerabild %s/%s: %s", area_id, cam_id, exc)

            result[str(cam_id)] = {
                "name":      cam_name,
                "image_url": image_url,
                "cam_id":    cam_id,
            }

        _LOGGER.debug("CamerasScraper: %d kameror för %s", len(result), area_id)
        return result
