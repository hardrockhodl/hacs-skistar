# SkiStar – Home Assistant HACS Integration

Unofficial Home Assistant integration for SkiStar resorts.  
Fetches weather, snow depth, lift status, and webcams from skistar.com.

---

## Summary

- Multi-resort support (separate instances)
- Parallel async scraping (fast updates)
- Graceful fallback on partial failures
- No API dependency, pure HTML endpoints

---

## Supported Resorts

| Key | Resort | Areas | Cameras |
|-----|------|------|--------|
| `are` | Åre | Åre by, Högzon, Björnen, Duved/Tegefjäll | 10 |
| `salen` | Sälen | Lindvallen, Högfjället, Tandådalen, Hundfjället | 7 |
| `vemdalen` | Vemdalen | Vemdalsskalet, Björnrike, Klövsjö/Storhogna | 8 |
| `trysil` | Trysil | Turistsentret, Skihytta, Fageråsen, Høgegga | 9 |
| `hemsedal` | Hemsedal | Hemsedal | 5 |
| `hammarbybacken` | Hammarbybacken | – | 1 |

---

## Features

### Sensors
- Temperature (top, valley)
- Feels-like temperature (top, valley)
- Wind (top, valley)
- Wind gust (top, valley)
- Snow depth per area
- Lift count (open / total)
- Slope count (open / total)

Sensor names are translated (English and Swedish) and follow the language set in Home Assistant.

### Binary Sensors
- One per lift
- State = open / closed
- Includes:
  - area
  - lift_type
  - queue_status
  - opening hours
  - closed reason

### Cameras
- Snapshot per webcam
- On-demand fetch
- Requires referer header

---

## Installation (HACS)

1. HACS → Integrations → Custom repositories  
2. Add:  
   https://github.com/hardrockhodl/hacs-skistar  
3. Category: Integration  
4. Install "SkiStar"  
5. Restart Home Assistant  

---

## Configuration

Settings → Devices & Services → Add Integration → SkiStar  

- Select resort  
- Set polling interval (default: 10 min)  

Supports multiple instances.

---

## Entities

### Weather

```
sensor.{resort}_{area}_top_temperature
sensor.{resort}_{area}_valley_temperature
sensor.{resort}_{area}_top_wind
sensor.{resort}_{area}_valley_wind
```

Attributes:
```
feels_like
wind_gust_ms
```

---

### Snow

```
sensor.{resort}_{area}_snow_depth
```

Attributes:
```
last_24h_cm
last_72h_cm
```

---

### Counts

```
sensor.{resort}_lifts_open
sensor.{resort}_slopes_open
```

Attributes:
```
total
closed
```

---

### Lifts

```
binary_sensor.{resort}_{lift_name}
```

Attributes:
```
area
lift_type
hours
queue_status
status_raw
closed_reason
```

---

### Cameras

```
camera.{resort}_{camera_name}
```

Attributes:
```
cam_id
image_url
```

---

## Architecture

```
DataUpdateCoordinator
├── WeatherScraper       (/Lpv/Forecast per area)
├── LiftsSlopesScraper   (base page + /SimpleView per area, parsed for both lifts and slopes)
├── SnowScraper          (/Lpv/SnowGraph)
└── CamerasScraper       (/WebCam endpoints)
```

Notes:
- Parallel requests via asyncio.gather, capped at 6 simultaneous requests  
- Uses Home Assistant's shared aiohttp session  
- HTML is parsed in the executor, never in the event loop  
- Last known state reused on partial failure for at most 3 updates, then the affected entities become unavailable  

---

## Requirements

```
Home Assistant >= 2024.8
beautifulsoup4 >= 4.12
```

---

## Limitations

- Hammarbybacken: camera only  
- Snow history not implemented  
- Snow area matching depends on static names  

---

## Contribute

```
git clone https://github.com/hardrockhodl/hacs-skistar
```

PRs and issues welcome.

---

## License

MIT
