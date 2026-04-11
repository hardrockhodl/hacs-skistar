# SkiStar – Home Assistant HACS Integration

En inofficiell Home Assistant-integration för SkiStar-anläggningar. Hämtar väder, snödjup, liftdata och webbkameror direkt från skistar.com.

## Funktioner

| Plattform | Entiteter |
|---|---|
| `sensor` | Temperatur och vind per delområde (topp/dal), snödjup per delområde, antal öppna liftar, antal öppna nedfarter |
| `binary_sensor` | En entitet per lift – `on` = öppen, `off` = stängd |
| `camera` | En entitet per webbkamera – hämtar aktuell snapshot |

## Stödda anläggningar

| Nyckel | Anläggning | Delområden | Kameror |
|---|---|---|---|
| `are` | Åre | Åre by, Högzon, Björnen, Duved/Tegefjäll | 10 |
| `salen` | Sälen | Lindvallen, Högfjället, Tandådalen, Hundfjället | 7 |
| `vemdalen` | Vemdalen | Vemdalsskalet, Björnrike, Klövsjö/Storhogna | 8 |
| `trysil` | Trysil | Turistsentret, Skihytta, Høgegga | 9 |
| `hemsedal` | Hemsedal | Hemsedal | 5 |
| `hammarbybacken` | Hammarbybacken | – (ingen väder/liftsida) | 1 |

## Installation via HACS

1. Öppna HACS i Home Assistant.
2. Gå till **Integrations → Custom repositories**.
3. Lägg till `https://github.com/hardrockhodl/hacs-skistar` med kategorin **Integration**.
4. Sök efter *SkiStar* och klicka **Download**.
5. Starta om Home Assistant.

## Konfiguration

1. Gå till **Inställningar → Enheter & tjänster → Lägg till integration**.
2. Sök efter *SkiStar*.
3. Välj anläggning i dropdown och sätt önskat uppdateringsintervall (standard 10 min).

Varje anläggning konfigureras som en separat integration. Du kan lägga till flera.

### Alternativ (Options)

Uppdateringsintervallet kan ändras när som helst utan att ta bort integrationen:  
**Inställningar → Enheter & tjänster → SkiStar → Konfigurera**.

## Entiteter

### Sensorer (`sensor`)

#### Väder – en sensor per delområde × position (topp/dal)

| Sensor | Enhet | Attribut |
|---|---|---|
| `…_{område}_{topp\|dal}_temperatur` | °C | `feels_like` |
| `…_{område}_{topp\|dal}_vind` | m/s | `wind_gust_ms` (m/s) |

> `wind_gust_ms`-attributet är i m/s, samma råenhet som `native_unit_of_measurement`.  
> HA konverterar state-värdet automatiskt (t.ex. till km/h) men konverterar aldrig attribut.

#### Snödjup – en sensor per delområde

| Sensor | Enhet | Attribut |
|---|---|---|
| `…_{område}_snodjup` | cm | `last_24h_cm`, `last_72h_cm` |

#### Räknarsensorer

| Sensor | Enhet | Attribut |
|---|---|---|
| `…_liftar_oppna` | st | `lifts_total`, `lifts_closed` |
| `…_nedfarter_oppna` | st | `slopes_total`, `slopes_closed` |

### Binära sensorer (`binary_sensor`)

En entitet per lift med `device_class: opening`.  
`on` = öppen, `off` = stängd.

Attribut: `lift_type` (t.ex. `lift-chairlift`, `lift-t-bar`, `lift-button-lift`, `lift-conveyor-belt`), `hours` (öppettider), `status_raw`.

Nya liftar plockas upp automatiskt utan att behöva ladda om integrationen.

### Kameror (`camera`)

Snapshot hämtas on-demand med korrekt `Referer: https://www.skistar.com/`-header som krävs av SkiStars bildserver. HA:s delade aiohttp-session återanvänds (`async_get_clientsession`).

Attribut: `cam_id`, `image_url`.

## Teknisk arkitektur

```
coordinator.py              DataUpdateCoordinator (asyncio.gather)
├── WeatherScraper          GET /Lpv/Forecast?lang=sv&area={area_key}
│                               per delområde × {tab_id}
├── LiftScraper             GET /…/vader-och-backar/?tab={tab_id}
│                               CSS: .lpvliftlistblock .lpv-list__item
├── SlopesScraper           GET /…/vader-och-backar/?tab={tab_id}
│                               CSS: .lpvslopelistblock .lpv-list__item
├── SnowScraper             GET /Lpv/SnowGraph?lang=sv&area={area_key}
│                               CSS: .lpv-info-snow__value-number
└── CamerasScraper          GET {base}WebCamList/
                                GET {base}WebCam/?webcamId={id}&areaId={area}
                                CSS: .fn-lpv-image-data-holder[data-range-mapper-value="0"]
```

Alla scrapers ärver från `BaseScraper` som tillhandahåller `_fetch_html(url) → BeautifulSoup`. Varje scraper hanterar sina egna URL:er och itererar över `resort["weather_areas"]` internt. Vid partiellt fel återanvänds föregående känt bra värde; `UpdateFailed` kastas bara om samtliga scrapers misslyckas.

Kameror som returnerar `{}` utan `image_url` (t.ex. vid nätverksfel mot `WebCam`-endpointen) hamnar ändå i listan med `image_url: null` och visas som otillgängliga i HA.

## Bekräftade endpoints (2026-04-11)

| Endpoint | Syfte |
|---|---|
| `/Lpv/Forecast?lang=sv&area={area_key}` | Väder per delområde |
| `/Lpv/SnowGraph?lang=sv&area={area_key}` | Snödjup per delområde |
| `{base}WebCamList/` | Lista alla kameror för en ort |
| `{base}WebCam/?webcamId={id}&areaId={area}` | Aktuell bild-URL per kamera |
| `/…/vader-och-backar/?tab={tab_id}` | Liftar och nedfarter (server-renderad) |

## Krav

- Home Assistant 2023.1 eller senare
- `aiohttp >= 3.9.0`
- `beautifulsoup4 >= 4.12.0`

## Kända begränsningar

- **Trysil Fageråsen**: Area-nyckeln för det fjärde delområdet (tab_id 89524) är ej verifierad och ingår inte.
- **Hemsedal & Hammarbybacken väder**: `tab_id` saknas; väder hämtas utan tab-parameter (Hemsedal) eller inte alls (Hammarbybacken).
- **Snödjup historikgraf**: JSON-endpointen `/Lpv/SnowDepthData` är implementerad i konstanter men används inte – säsongshistoriken kräver ytterligare entity-design.

## Licens

MIT
