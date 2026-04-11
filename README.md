# SkiStar – Home Assistant HACS Integration

En inofficiell Home Assistant-integration för SkiStar-anläggningar. Hämtar väder, snödjup, liftdata och webbkameror direkt från skistar.com.

## Stödda anläggningar

| Nyckel | Anläggning | Delområden | Kameror |
|---|---|---|---|
| `are` | Åre | Åre by, Högzon, Björnen, Duved/Tegefjäll | 10 |
| `salen` | Sälen | Lindvallen, Högfjället, Tandådalen, Hundfjället | 7 |
| `vemdalen` | Vemdalen | Vemdalsskalet, Björnrike, Klövsjö/Storhogna | 8 |
| `trysil` | Trysil | Turistsentret, Skihytta, Høyfjellssenteret/Fageråsen, Høgegga | 9 |
| `hemsedal` | Hemsedal | Hemsedal | 5 |
| `hammarbybacken` | Hammarbybacken | – (ingen väder/liftsida) | 1 |

## Funktioner

| Plattform | Beskrivning |
|---|---|
| `sensor` | Temperatur och vind per delområde × position (topp/dal), snödjup per delområde, antal öppna liftar, antal öppna nedfarter |
| `binary_sensor` | En entitet per lift – `on` = öppen, `off` = stängd |
| `camera` | En snapshot per webbkamera |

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

Uppdateringsintervallet kan ändras när som helst utan att ta bort integrationen:
**Inställningar → Enheter & tjänster → SkiStar → Konfigurera**.

## Entiteter

### Sensorer (`sensor`)

#### Väder – en sensor per delområde × position (topp/dal)

| Sensor | Enhet | Attribut |
|---|---|---|
| `…_{område}_topp_temperatur` | °C | `feels_like` (°C) |
| `…_{område}_dal_temperatur` | °C | `feels_like` (°C) |
| `…_{område}_topp_vind` | m/s | `wind_gust_ms` (m/s) |
| `…_{område}_dal_vind` | m/s | `wind_gust_ms` (m/s) |

`wind_gust_ms` är i m/s – samma råenhet som state-värdet. HA konverterar aldrig attribut, bara state, så enheten matchar alltid.

#### Snödjup – en sensor per delområde

| Sensor | Enhet | Attribut |
|---|---|---|
| `…_{område}_snodjup` | cm | `last_24h_cm`, `last_72h_cm` |

#### Räknarsensorer – en per ort

| Sensor | Enhet | Attribut |
|---|---|---|
| `…_liftar_oppna` | liftar | `lifts_total`, `lifts_closed` |
| `…_nedfarter_oppna` | nedfarter | `slopes_total`, `slopes_closed` |

Räknarna hämtas primärt från SkiStars inbyggda räknarblock på sidan (`XX / YY`-formatet). Individuell räkning används som fallback.

### Binära sensorer (`binary_sensor`)

En entitet per lift med `device_class: opening`.

| Attribut | Värde |
|---|---|
| `lift_type` | `lift-chairlift`, `lift-t-bar`, `lift-button-lift`, `lift-conveyor-belt` m.fl. |
| `hours` | Öppettider, t.ex. `9:00 – 16:30` (finns bara när liften är öppen) |
| `queue_status` | `none` (ingen kö), `light` (lite kö), `short` (kort kö), `long` (lång kö), `null` (ej tillgänglig) |
| `status_raw` | `open`, `closed`, `unknown` |

Ikonen väljs automatiskt utifrån `lift_type`:

| Typ | Ikon |
|---|---|
| Stolift / kabinbana | `mdi:chair-rolling` |
| T-bar / knubblift | `mdi:ski` |
| Rullband | `mdi:escalator` |
| Övriga | `mdi:gondola` |

Nya liftar plockas upp automatiskt utan att behöva ladda om integrationen.

### Kameror (`camera`)

Snapshot hämtas on-demand. Kräver `Referer: https://www.skistar.com/`-header som valideras av SkiStars bildserver.

| Attribut | Beskrivning |
|---|---|
| `cam_id` | SkiStars interna kamera-ID |
| `image_url` | Direktlänk till aktuell bild |

## Teknisk arkitektur

```
coordinator.py              DataUpdateCoordinator (asyncio.gather, return_exceptions=True)
├── WeatherScraper          GET /Lpv/Forecast?lang=sv&area={area_key}
│                               en request per delområde, parallellt
├── LiftScraper             GET /…/vader-och-backar/   → extraherar button[data-url]
│                               GET {data-url}/SimpleView/ per delområde (parallellt)
│                               Totaler: .lpv-list__header "X av Y liftar"
│                               (Hemsedal-undantag: ingen data-url → parsar huvudsida direkt)
├── SlopesScraper           GET /…/vader-och-backar/   (basadressen, ett anrop)
│                               CSS: .lpvslopelistblock .lpv-list__group (utan deviation)
│                               Totaler: .lpv-list__header "X av Y pister"
├── SnowScraper             GET /Lpv/SnowGraph?lang=sv&area={first_area_key}
│                               Returnerar alla delområden i ett svar
│                               CSS: .lpv-info-box__grid-wrapper-item
└── CamerasScraper          GET {base}WebCamList/
                                GET {base}WebCam/?webcamId={id}&areaId={area}
                                CSS: .fn-lpv-image-data-holder[data-range-mapper-value="0"]
```

**Obs:** Liftdata laddas dynamiskt via `AsyncContentLoader` på klientsidan. Varje delområdes liftlista hämtas från sin `/SimpleView/`-endpoint (server-renderad HTML). Pistlistan för hela orten finns däremot på basadressen.

Alla scrapers ärver från `BaseScraper` som tillhandahåller en delad `aiohttp.ClientSession` och `_fetch_html(url) → BeautifulSoup`. Vid partiellt fel återanvänds föregående känt bra värde; `UpdateFailed` kastas bara om samtliga scrapers misslyckas.

## Bekräftade endpoints

| Endpoint | Syfte |
|---|---|
| `/Lpv/Forecast?lang=sv&area={area_key}` | Väder per delområde |
| `/Lpv/SnowGraph?lang=sv&area={area_key}` | Snödjup, alla delområden i ett svar |
| `/…/vader-och-backar/` | Liftar, nedfarter och räknare (server-renderad) |
| `{base}WebCamList/` | Lista kameror för en ort |
| `{base}WebCam/?webcamId={id}&areaId={area}` | Aktuell bild-URL per kamera |

## Krav

- Home Assistant 2023.1 eller senare
- `aiohttp >= 3.9.0`
- `beautifulsoup4 >= 4.12.0`

## Kända begränsningar

- **Hammarbybacken**: Ingen väder- eller liftsida finns. Integrationen skapar bara kameraentiteter för denna ort.
- **Snödjup historikgraf**: JSON-endpointen `/Lpv/SnowDepthData` är implementerad i konstanter men används inte — säsongshistoriken kräver ytterligare entity-design.
- **Snömatchning**: `SnowScraper` matchar delområden via rubriktexten i HTML:en mot `name`-fältet i `const.py`. Om SkiStar ändrar stavning visas ett debug-meddelande i loggen (`okänd rubrik`).

## Licens

MIT
