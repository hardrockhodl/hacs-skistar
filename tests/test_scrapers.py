"""Tester för scrapers – parsning av syntetisk HTML och antal HTTP-anrop.

HTML-fixturerna följer strukturen som dokumenteras i respektive scraper-modul.
"""
from __future__ import annotations

import asyncio
import threading
from typing import Any

import aiohttp
import pytest

from custom_components.skistar.const import (
    FORECAST_URL,
    KEY_LIFTS,
    KEY_SLOPES,
    SKISTAR_RESORTS,
    SNOW_GRAPH_URL,
    WEBCAM_IMAGE_URL,
    WEBCAM_LIST_URL,
)
from custom_components.skistar.scrapers import (
    CamerasScraper,
    LiftsSlopesScraper,
    SnowScraper,
    WeatherScraper,
)
from custom_components.skistar.scrapers import base as base_module

# ---------------------------------------------------------------------------
# Falsk aiohttp-session
# ---------------------------------------------------------------------------

class _FakeResponse:
    def __init__(self, text: str) -> None:
        self._text = text

    async def __aenter__(self) -> "_FakeResponse":
        return self

    async def __aexit__(self, *_exc: Any) -> bool:
        return False

    def raise_for_status(self) -> None:
        return None

    async def text(self) -> str:
        return self._text


class FakeSession:
    """Svarar med förinlagd HTML per URL och loggar alla anrop."""

    def __init__(self, pages: dict[str, str]) -> None:
        self.pages = pages
        self.calls: list[str] = []

    def get(self, url: str, **_kwargs: Any) -> _FakeResponse:
        self.calls.append(url)
        if url not in self.pages:
            raise aiohttp.ClientError(f"404: {url}")
        return _FakeResponse(self.pages[url])


# ---------------------------------------------------------------------------
# HTML-fixturer
# ---------------------------------------------------------------------------

ARE = SKISTAR_RESORTS["are"]
HEMSEDAL = SKISTAR_RESORTS["hemsedal"]

AREA_URL_BY    = "https://www.skistar.com/sv/are/are-by/SimpleView/"
AREA_URL_DUVED = "https://www.skistar.com/sv/are/duved/SimpleView/"

MAIN_HTML = """
<button class="c-tabs__tab" data-url="/sv/are/are-by/SimpleView/">Åre By</button>
<button class="c-tabs__tab" data-url="/sv/are/duved/SimpleView/">Duved/Tegefjäll</button>
<button class="c-tabs__tab" data-url="/sv/are/are-by/SimpleView/">Åre By</button>
<button data-url="">Tom</button>
"""


def _lift(number: str, name: str, status: str, extra: str = "", queue: str = "") -> str:
    queue_html = (
        f'<div class="c-lpv-list__item-queue-status c-lpv-list__item-queue-status--{queue}">kö</div>'
        if queue else ""
    )
    return f"""
    <li class="c-lpv-list__item c-lpv-list__item--is-interactive">
      <button class="c-lpv-list__item-trigger"><span>{name}, {number}</span></button>
      <div class="c-lpv-list__item-icon c-lpv-list__lift-icon">
        <div class="c-lpv-list__item-icon-text c-lpv-list__lift-icon-text">{number}</div>
      </div>
      <div class="c-lpv-list__item-text">
        <div class="c-lpv-list__item-name">{name}</div>
        <div class="c-lpv-list__item-status c-lpv-list__item-status--is-{status}">{extra}</div>
        {queue_html}
      </div>
    </li>"""


def _slope(number: str, name: str, status: str, difficulty: str, info: str = "") -> str:
    info_html = (
        '<div class="c-lpv-list__item-status c-lpv-list__item-status--is-info">'
        f'<span class="fa-regular fa-circle-info c-icon"></span><span>{info}</span></div>'
        if info else ""
    )
    label = "Öppen" if status == "open" else "Stängd"
    return f"""
    <li class="c-lpv-list__item c-lpv-list__item--is-interactive">
      <button class="c-lpv-list__item-trigger"><span>{name}, {number}</span></button>
      <div class="c-lpv-list__item-icon c-lpv-list__slope-icon c-lpv__slope-icon c-lpv__slope-icon--{difficulty}">
        <div class="c-lpv-list__item-icon-text c-lpv__slope-icon-text c-lpv-list__slope-icon-text">{number}</div>
      </div>
      <div class="c-lpv-list__item-text">
        <div class="c-lpv-list__item-name">{name}</div>
        <div class="c-lpv-list__item-status c-lpv-list__item-status--is-{status}">{label}</div>
        {info_html}
      </div>
    </li>"""


def _area_html(
    lifts: str, slopes: str, deviation: str = "",
    lift_header: str = "", slope_header: str = "", lift_icon: str = "fa-lift-gondola",
) -> str:
    def header(text: str) -> str:
        return f'<div class="c-lpv-list__header">{text}</div>' if text else ""

    return f"""
<div class="lpvliftlistblock"><div class="c-lpv-list">
  {header(lift_header)}
  <div class="c-lpv-list__group">
    <button class="c-collapse__toggle c-lpv-list__group-toggle">
      <span class="fa-kit {lift_icon} c-icon c-lpv-list__group-toggle-type-icon"></span>
      <span class="c-lpv-list__group-toggle-text">Liftar</span>
    </button>
    <ul class="c-lpv-list__items">{lifts}</ul>
  </div>
</div></div>
<div class="lpvslopelistblock"><div class="c-lpv-list">
  {header(slope_header)}
  <div class="c-lpv-list__group">
    <button class="c-lpv-list__group-toggle c-lpv-list__group-toggle--deviation"></button>
    <ul class="c-lpv-list__items">{deviation}</ul>
  </div>
  <div class="c-lpv-list__group">
    <button class="c-lpv-list__group-toggle"></button>
    <ul class="c-lpv-list__items">{slopes}</ul>
  </div>
</div></div>"""


_BY_LIFTS = (
    _lift("Å29", "Kabinbanan", "open",
          "<span>Öppen</span><span>9:00 – 15:00</span><span>18:00 – 20:00</span>", queue="red")
    + _lift("Å34", "Fjällgårdsexpressen", "closed", "<span>Stängd pga vind</span>")
)
_BY_SLOPES = (
    _slope("1", "Gästrappet", "open", "red")
    + _slope("8", "Frida", "closed", "blue-park", info="Snöbrist")
)
_BY_DEVIATION = _slope("8", "Frida", "closed", "blue-park", info="Snöbrist")

AREA_BY_HTML = _area_html(
    _BY_LIFTS, _BY_SLOPES, _BY_DEVIATION,
    lift_header="2 av 3 liftar öppna för säsongen",
    slope_header="1 av 3 pister öppna för säsongen",
)
AREA_BY_NO_HEADERS_HTML = _area_html(_BY_LIFTS, _BY_SLOPES, _BY_DEVIATION)
AREA_DUVED_HTML = _area_html(
    lifts=_lift("D9", "Tegeliften", "closed", "Stängd"),
    slopes=_slope("3", "Byrännet", "closed", "green", info="Information"),
    lift_header="1 av 1 liftar öppna för säsongen",
    slope_header="1 av 2 pister öppna för säsongen",
    lift_icon="fa-lift-t-bar",
)


def _weather_item(temp: str, feels: str, wind: str, gust: str = "") -> str:
    gust_html = f'<span class="c-lpv-info-list__value--gust">Vindbyar {gust}</span>' if gust else ""
    return f"""
  <div class="c-lpv-info-weather-summary__item">
    <div class="c-lpv-info-weather">
      <h5 class="c-lpv-info-weather__text">{temp}</h5>
      <span class="c-lpv-info-weather__description">känns som {feels}</span>
    </div>
    <ul class="c-lpv-info-list"><li class="c-lpv-info-list__item">
      <span class="c-lpv-info-list__label"></span>
      <span class="c-lpv-info-list__value"><span>{wind}</span>{gust_html}</span>
    </li></ul>
  </div>"""


# Första summeringen är "Just nu"; den andra är en timprognos som ska ignoreras.
FORECAST_HTML = f"""
<div class="c-lpv-info-weather-summary">
  <div class="c-lpv-info-weather-summary__heading">Just nu</div>
  {_weather_item("-5 °C", "-12 °C", "6 m/s", "10 m/s")}
  {_weather_item("-2 °C", " °C", "3 m/s")}
</div>
<div class="c-lpv-info-weather-summary">
  <div class="c-lpv-info-weather-summary__heading">09:00 - 10:00</div>
  {_weather_item("-20 °C", "-30 °C", "15 m/s", "25 m/s")}
  {_weather_item("-19 °C", "-29 °C", "14 m/s", "24 m/s")}
</div>"""

SNOW_HTML = """
<div class="c-lpv-info-box__grid-wrapper-item">
  <h5 class="c-lpv-info-box__heading"><span>Åre By</span></h5>
  <div class="c-lpv-info-snow"><h5 class="c-lpv-info-snow__value">
    <span class="c-lpv-info-snow__value-number">54</span>
    <span class="c-lpv-info-snow__value-unit">cm</span>
  </h5></div>
  <div class="c-lpv-info-latest-snow"><ul class="c-lpv-info-list">
    <li class="c-lpv-info-list__item"><span class="c-lpv-info-list__label">24H:</span>
      <span class="c-lpv-info-list__value">0 cm</span></li>
    <li class="c-lpv-info-list__item"><span class="c-lpv-info-list__label">72H:</span>
      <span class="c-lpv-info-list__value">2 cm</span></li>
  </ul></div>
</div>
<div class="c-lpv-info-box__grid-wrapper-item">
  <h5 class="c-lpv-info-box__heading"><span>Okänt område</span></h5>
  <span class="c-lpv-info-snow__value-number">99</span>
</div>"""

CAM_LIST_HTML = """
<button class="fn-lpv-webcam__load-camera" data-webcam-id="77" data-webcam-name="Stjärntorget"></button>
<button class="fn-lpv-webcam__load-camera" data-webcam-id="44">Kabinbanan</button>
<div data-webcam-id="77" data-webcam-name="Stjärntorget"></div>
<div data-webcam-id="abc"></div>
"""


def _cam_url(cam_id: int) -> str:
    return WEBCAM_IMAGE_URL.format(
        webcam_base=ARE["webcam_base_url"], cam_id=cam_id, area_id=ARE["area_id"]
    )


# ---------------------------------------------------------------------------
# Liftar + nedfarter
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_lifts_and_slopes_fetch_each_page_once():
    session = FakeSession({
        ARE["lifts_url"]: MAIN_HTML,
        AREA_URL_BY:      AREA_BY_HTML,
        AREA_URL_DUVED:   AREA_DUVED_HTML,
    })
    result = await LiftsSlopesScraper(session, ARE).fetch()

    # Huvudsidan + en gång per unikt delområde – inte en gång per scraper
    assert sorted(session.calls) == sorted([ARE["lifts_url"], AREA_URL_BY, AREA_URL_DUVED])

    lifts = {l["name"]: l for l in result[KEY_LIFTS]["lifts"]}
    assert list(lifts) == ["are_by_Å29_kabinbanan", "are_by_Å34_fjallgardsexpressen",
                           "duved_tegefjall_D9_tegeliften"]
    kabin = lifts["are_by_Å29_kabinbanan"]
    assert kabin["status"] == "open"
    assert kabin["hours"] == "9:00 – 15:00, 18:00 – 20:00"
    assert kabin["queue_status"] == "long"
    assert kabin["lift_type"] == "gondola"
    assert kabin["area"] == "Åre By"
    assert lifts["are_by_Å34_fjallgardsexpressen"]["queue_status"] is None
    assert lifts["duved_tegefjall_D9_tegeliften"]["lift_type"] == "draglift"
    assert lifts["are_by_Å34_fjallgardsexpressen"]["closed_reason"] == "Stängd pga vind"
    assert lifts["duved_tegefjall_D9_tegeliften"]["closed_reason"] is None

    # Delområdenas översiktsrader summeras och vinner över egen räkning
    assert result[KEY_LIFTS]["lifts_open"] == 3
    assert result[KEY_LIFTS]["lifts_total"] == 4
    assert result[KEY_LIFTS]["lifts_closed"] == 1

    slopes = {s["name"]: s for s in result[KEY_SLOPES]["slopes"]}
    assert list(slopes) == ["are_by_1_gastrappet", "are_by_8_frida", "duved_tegefjall_3_byrannet"]
    assert slopes["are_by_8_frida"]["difficulty"] == "blue-park"
    assert slopes["are_by_8_frida"]["closed_reason"] == "Snöbrist"
    assert slopes["are_by_1_gastrappet"]["status"] == "open"
    assert slopes["are_by_1_gastrappet"]["difficulty"] == "red"
    assert slopes["duved_tegefjall_3_byrannet"]["closed_reason"] is None   # "Information" är ingen orsak
    assert result[KEY_SLOPES]["slopes_open"] == 2
    assert result[KEY_SLOPES]["slopes_total"] == 5


@pytest.mark.asyncio
async def test_lifts_and_slopes_embedded_in_main_page():
    """Hemsedal: inga button[data-url] → listorna parsas ur huvudsidan."""
    session = FakeSession({HEMSEDAL["lifts_url"]: AREA_BY_HTML})
    result = await LiftsSlopesScraper(session, HEMSEDAL).fetch()

    assert session.calls == [HEMSEDAL["lifts_url"]]
    assert [l["name"] for l in result[KEY_LIFTS]["lifts"]] == [
        "hemsedal_Å29_kabinbanan", "hemsedal_Å34_fjallgardsexpressen",
    ]
    # Sidans egna översiktsrader används
    assert result[KEY_LIFTS]["lifts_open"] == 2
    assert result[KEY_LIFTS]["lifts_total"] == 3
    assert result[KEY_SLOPES]["slopes_open"] == 1
    assert result[KEY_SLOPES]["slopes_total"] == 3


@pytest.mark.asyncio
async def test_lifts_and_slopes_counted_when_overview_is_missing():
    session = FakeSession({HEMSEDAL["lifts_url"]: AREA_BY_NO_HEADERS_HTML})
    result = await LiftsSlopesScraper(session, HEMSEDAL).fetch()

    assert result[KEY_LIFTS]["lifts_open"] == 1
    assert result[KEY_LIFTS]["lifts_total"] == 2
    assert result[KEY_SLOPES]["slopes_open"] == 1
    assert result[KEY_SLOPES]["slopes_total"] == 2


@pytest.mark.asyncio
async def test_lifts_and_slopes_area_failure_keeps_other_areas():
    session = FakeSession({ARE["lifts_url"]: MAIN_HTML, AREA_URL_BY: AREA_BY_HTML})
    result = await LiftsSlopesScraper(session, ARE).fetch()

    assert len(result[KEY_LIFTS]["lifts"]) == 2
    assert len(result[KEY_SLOPES]["slopes"]) == 2
    # Ett delområde saknas → summan av översiktsrader vore fel, räkna själv
    assert result[KEY_LIFTS]["lifts_open"] == 1
    assert result[KEY_LIFTS]["lifts_total"] == 2


@pytest.mark.asyncio
async def test_lifts_and_slopes_main_page_failure_returns_empty():
    assert await LiftsSlopesScraper(FakeSession({}), ARE).fetch() == {}


@pytest.mark.asyncio
async def test_lifts_and_slopes_nothing_parsed_gives_empty_dicts():
    """En sida utan vare sig listor eller översikt ska inte räknas som färsk data."""
    session = FakeSession({HEMSEDAL["lifts_url"]: "<html><body>Underhåll</body></html>"})
    result = await LiftsSlopesScraper(session, HEMSEDAL).fetch()
    assert result == {KEY_LIFTS: {}, KEY_SLOPES: {}}


# ---------------------------------------------------------------------------
# Väder, snö, kameror
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_weather_parses_all_areas_and_survives_one_failure():
    pages = {
        FORECAST_URL.format(area_key=key): FORECAST_HTML
        for key in ARE["weather_areas"] if key != "duved"
    }
    session = FakeSession(pages)
    result = await WeatherScraper(session, ARE).fetch()

    assert len(session.calls) == len(ARE["weather_areas"])
    assert set(result) == {
        "areby_topp", "areby_dal", "hogzon_topp", "hogzon_dal", "bjornen_topp", "bjornen_dal",
    }
    assert result["areby_topp"] == {
        "area_name": "Åre by", "position": "topp",
        "temperature": -5.0, "feels_like": -12.0,
        "wind_speed": 6.0, "wind_gust_ms": 10.0,
    }
    assert result["areby_dal"]["temperature"] == -2.0
    assert result["areby_dal"]["feels_like"] is None
    assert result["areby_dal"]["wind_speed"] == 3.0
    assert result["areby_dal"]["wind_gust_ms"] is None


@pytest.mark.asyncio
async def test_snow_matches_headings_to_areas():
    session = FakeSession({SNOW_GRAPH_URL.format(area_key="areby"): SNOW_HTML})
    result = await SnowScraper(session, ARE).fetch()

    assert len(session.calls) == 1
    assert result == {
        "areby": {"area_name": "Åre by", "depth_cm": 54, "last_24h_cm": 0, "last_72h_cm": 2}
    }


@pytest.mark.asyncio
async def test_cameras_fetch_each_camera_once():
    session = FakeSession({
        WEBCAM_LIST_URL.format(webcam_base=ARE["webcam_base_url"]): CAM_LIST_HTML,
        _cam_url(77): '<div class="fn-lpv-image-data-holder" data-range-mapper-value="0" '
                      'data-image-url="https://img.example/77.jpg"></div>',
        _cam_url(44): '<img class="fn-lpv-webcam__image" src="https://img.example/44.jpg">',
    })
    result = await CamerasScraper(session, ARE).fetch()

    assert len(session.calls) == 3   # listan + två unika kameror
    assert result == {
        "77": {"name": "Stjärntorget", "image_url": "https://img.example/77.jpg", "cam_id": 77},
        "44": {"name": "Kabinbanan",   "image_url": "https://img.example/44.jpg", "cam_id": 44},
    }


@pytest.mark.asyncio
async def test_cameras_fall_back_to_known_cameras():
    result = await CamerasScraper(FakeSession({}), ARE).fetch()

    assert set(result) == {str(cam_id) for cam_id in ARE["cameras"]}
    assert result["77"] == {"name": "Stjärntorget", "image_url": None, "cam_id": 77}


# ---------------------------------------------------------------------------
# Tvärgående
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_html_is_parsed_outside_the_event_loop(monkeypatch):
    loop_thread = threading.get_ident()
    parse_threads: list[int] = []
    real_make_soup = base_module.make_soup

    def recording_make_soup(html: str):
        parse_threads.append(threading.get_ident())
        return real_make_soup(html)

    for module_name in ("lifts_slopes", "weather", "snow", "cameras"):
        monkeypatch.setattr(
            f"custom_components.skistar.scrapers.{module_name}.make_soup", recording_make_soup
        )

    session = FakeSession({
        ARE["lifts_url"]: MAIN_HTML,
        AREA_URL_BY:      AREA_BY_HTML,
        AREA_URL_DUVED:   AREA_DUVED_HTML,
        SNOW_GRAPH_URL.format(area_key="areby"): SNOW_HTML,
        WEBCAM_LIST_URL.format(webcam_base=ARE["webcam_base_url"]): CAM_LIST_HTML,
        **{FORECAST_URL.format(area_key=key): FORECAST_HTML for key in ARE["weather_areas"]},
    })
    await asyncio.gather(
        LiftsSlopesScraper(session, ARE).fetch(),
        WeatherScraper(session, ARE).fetch(),
        SnowScraper(session, ARE).fetch(),
        CamerasScraper(session, ARE).fetch(),
    )

    assert len(parse_threads) >= 9
    assert loop_thread not in parse_threads


@pytest.mark.asyncio
async def test_semaphore_caps_concurrent_requests():
    active = 0
    peak = 0

    class SlowResponse(_FakeResponse):
        async def __aenter__(self):
            nonlocal active, peak
            active += 1
            peak = max(peak, active)
            await asyncio.sleep(0.01)
            return self

        async def __aexit__(self, *_exc):
            nonlocal active
            active -= 1
            return False

    class SlowSession(FakeSession):
        def get(self, url, **_kwargs):
            self.calls.append(url)
            return SlowResponse(FORECAST_HTML)

    session = SlowSession({})
    await WeatherScraper(session, ARE, asyncio.Semaphore(2)).fetch()

    assert len(session.calls) == len(ARE["weather_areas"])
    assert peak == 2
