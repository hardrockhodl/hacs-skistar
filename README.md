# SkiStar – Home Assistant HACS Integration

En inofficiell Home Assistant-integration för SkiStar-anläggningar. Hämtar väder, liftdata och webbkameror direkt från skistar.com.

## Funktioner

| Plattform | Entiteter |
|---|---|
| `sensor` | Temperatur och vind per delområde (topp/dal), antal öppna liftar, antal öppna nedfarter |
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
| `hammarbybacken` | Hammarbybacken | Hammarbybacken | 1 |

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

Namnformat: `sensor.skistar_{ort}_{delområde}_{topp|dal}_{mått}`

| Sensor | Enhet | Attribut |
|---|---|---|
| `…_temperatur` | °C | `feels_like` |
| `…_vind` | m/s | `wind_gust` |
| `…_liftar_oppna` | st | `lifts_total`, `lifts_closed` |
| `…_nedfarter_oppna` | st | `slopes_total`, `slopes_closed` |

### Binära sensorer (`binary_sensor`)

En entitet per lift med `device_class: opening`.  
`on` = öppen, `off` = stängd.  
Attribut: `lift_type`, `status_raw`.

Nya liftar plockas upp automatiskt utan att behöva ladda om integrationen.

### Kameror (`camera`)

Snapshot hämtas on-demand från SkiStars bekräftade bildendpoint:

```
GET {webcam_base}WebCam/?webcamId={id}&areaId={area}
CSS: .fn-lpv-image-data-holder[data-range-mapper-value="0"][data-image-url]
```

Attribut: `cam_id`, `image_url`.

## Teknisk arkitektur

```
coordinator.py          DataUpdateCoordinator
└── asyncio.gather()
    ├── WeatherScraper  GET /Lpv/Forecast?lang=sv&area={area_key}
    ├── LiftScraper     GET /…/liftar-och-pistor/  (heuristiska selektorer*)
    ├── SlopesScraper   GET /…/liftar-och-pistor/  (heuristiska selektorer*)
    └── CamerasScraper  GET {base}WebCamList/ + WebCam/?webcamId=…
```

\* Liftdata-selektorerna är ännu ej bekräftade via DevTools – se [Kända begränsningar](#kända-begränsningar).

Alla scrapers ärver från `BaseScraper` som hanterar aiohttp-sessionen, HTTP-headers och HTML-parsning med BeautifulSoup4. Vid partiellt fel återanvänds föregående känt bra värde; `UpdateFailed` kastas bara om samtliga scrapers misslyckas.

## Kända begränsningar

- **Liftdata**: CSS-selektorerna för liftar och nedfarter är heuristiska och ej bekräftade mot SkiStars produktionssida. Entiteterna kan sakna data tills selektorerna verifierats via DevTools på `/liftar-och-pistor/`.
- **Hemsedal & Hammarbybacken väder**: `tab_id` är okänt; vädersensorer för dessa anläggningar skapas inte förrän ID:t bekräftats.
- **Trysil Fageråsen**: Area-nyckeln `fagerasen` (tab_id 89524) är ej verifierad.
- **Snödjup (graf)**: Snödjupsdata kräver JS-rendering (`data-graph-url`) och är ej implementerat.

## Krav

- Home Assistant 2023.1 eller senare
- `aiohttp >= 3.9.0`
- `beautifulsoup4 >= 4.12.0`

## Licens

MIT