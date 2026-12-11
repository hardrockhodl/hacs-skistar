"""
const.py – Skistar HACS Integration
Alla värden bekräftade via skistar_discover.py (2026-04-11)
"""

DOMAIN = "skistar"
ATTRIBUTION = "Data provided by SkiStar AB"

# ---------------------------------------------------------------------------
# Config-flow keys
# ---------------------------------------------------------------------------
CONF_RESORT = "resort"
CONF_SCAN_INTERVAL = "scan_interval"

DEFAULT_SCAN_INTERVAL = 10  # minuter (600 s)

# ---------------------------------------------------------------------------
# URL-mönster (bekräftade från main-scripts.min.js reverse-engineering)
# ---------------------------------------------------------------------------
FORECAST_URL     = "https://www.skistar.com/Lpv/Forecast?lang=sv&area={area_key}"
SNOW_GRAPH_URL   = "https://www.skistar.com/Lpv/SnowGraph?lang=sv&area={area_key}"
SNOW_DATA_URL    = "https://www.skistar.com/Lpv/SnowDepthData?lang=sv&areaId={area_key}&seasonIndex=0"
WEBCAM_LIST_URL  = "{webcam_base}WebCamList/"
WEBCAM_IMAGE_URL = "{webcam_base}WebCam/?webcamId={cam_id}&areaId={area_id}"
# Bild-URL extraheras via:
#   .fn-lpv-image-data-holder[data-range-mapper-value="0"][data-image-url]

# ---------------------------------------------------------------------------
# Coordinator data-keys
# ---------------------------------------------------------------------------
KEY_WEATHER = "weather"
KEY_LIFTS   = "lifts"
KEY_SLOPES  = "slopes"
KEY_SNOW    = "snow"
KEY_CAMERAS = "cameras"

# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------
REQUEST_TIMEOUT = 20  # sekunder
MAX_CONCURRENT_REQUESTS = 6  # samtidiga anrop mot skistar.com per resort

# Antal uppdateringar i rad som en datakälla får misslyckas innan dess
# senast kända värden slängs och entiteterna blir otillgängliga.
MAX_STALE_UPDATES = 3
USER_AGENT = (
    "Mozilla/5.0 (compatible; HomeAssistant/SkiStar-integration; "
    "+https://github.com/hardrockhodl/hacs-skistar)"
)

# ---------------------------------------------------------------------------
# HA platforms
# ---------------------------------------------------------------------------
PLATFORMS = ["sensor", "binary_sensor", "camera"]

# ---------------------------------------------------------------------------
# Resort definitions – alla bekräftade 2026-04-11
# ---------------------------------------------------------------------------
SKISTAR_RESORTS: dict[str, dict] = {
    # ─────────────────────────────────────────────────────────────────────
    "are": {
        "name": "Åre",
        "slug": "are",
        "area_id": "are",
        "lifts_url": "https://www.skistar.com/sv/vara-skidorter/are/vinter-i-are/vader-och-backar/",
        "webcam_base_url": (
            "https://www.skistar.com/en/ski-destinations/are/"
            "winter-in-are/weather-and-slopes/webcams-are/"
        ),
        "weather_areas": {
            # snow_name = exakt rubrik i /Lpv/SnowGraph (bekräftad 2026-04-11)
            "areby":   {"name": "Åre by",          "tab_id": 89089, "snow_name": "Åre By"},
            "hogzon":  {"name": "Åre Högzon",       "tab_id": 89088, "snow_name": "Högzon"},
            "bjornen": {"name": "Åre Björnen",      "tab_id": 89087, "snow_name": "Björnen"},
            "duved":   {"name": "Duved/Tegefjäll",  "tab_id": 89086, "snow_name": "Duved"},
        },
        "cameras": {
            77:  "Stjärntorget",
            44:  "Kabinbanan (Å29) Bergstation",
            61:  "Tegeliften (D9) Bergstation",
            63:  "Fjällgårdsexpressen (Å34) Bergstation",
            46:  "Åreskutan",
            62:  "Tväråvalvet",
            49:  "Förberget",
            45:  "VM Platån",
            48:  "Duved",
            56:  "Vargenliften (B42) Bergstation",
        },
    },

    # ─────────────────────────────────────────────────────────────────────
    "salen": {
        "name": "Sälen",
        "slug": "salen",
        "area_id": "salen",
        "lifts_url": "https://www.skistar.com/sv/vara-skidorter/salen/vinter-i-salen/vader-och-backar/",
        "webcam_base_url": (
            "https://www.skistar.com/en/ski-destinations/salen/"
            "winter-in-salen/weather-slopes/webcams-salen/"
        ),
        "weather_areas": {
            # snow_name = förväntad rubrik i /Lpv/SnowGraph (ej bekräftad – verifiera mot loggen)
            "lindvallen":  {"name": "Lindvallen",  "tab_id": 88970, "snow_name": "Lindvallen"},
            "hogfjallet":  {"name": "Högfjället",  "tab_id": 89047, "snow_name": "Högfjället"},
            "tandadalen":  {"name": "Tandådalen",  "tab_id": 89060, "snow_name": "Tandådalen"},
            "hundfjallet": {"name": "Hundfjället", "tab_id": 89074, "snow_name": "Hundfjället"},
        },
        "cameras": {
            142: "Gustav Berg",
            11:  "Lindvallen Gustavbacken",
            12:  "Lindvallen Valleberget",
            7:   "Högfjället",
            87:  "Tandådalen topp",
            80:  "Tandådalen Östra",
            2:   "Hundfjällstorget",
        },
    },

    # ─────────────────────────────────────────────────────────────────────
    "vemdalen": {
        "name": "Vemdalen",
        "slug": "vemdalen",
        "area_id": "vemdalen",
        "lifts_url": "https://www.skistar.com/sv/vara-skidorter/vemdalen/vinter-i-vemdalen/vader-och-backar/",
        "webcam_base_url": (
            "https://www.skistar.com/en/ski-destinations/vemdalen/"
            "winter-in-vemdalen/weather-and-slopes/webcams-vemdalen/"
        ),
        "weather_areas": {
            # snow_name = förväntad rubrik i /Lpv/SnowGraph (ej bekräftad – verifiera mot loggen)
            # OBS: area_key "vemdalen" krävs för /Lpv/Forecast och /Lpv/SnowGraph
            "vemdalsskalet": {"name": "Vemdalsskalet",     "tab_id": 89416, "snow_name": "Vemdalsskalet"},
            "bjornrike":     {"name": "Björnrike",          "tab_id": 89414, "snow_name": "Björnrike"},
            "vemdalen":      {"name": "Klövsjö/Storhogna", "tab_id": 89415, "snow_name": "Klövsjö/Storhogna"},
        },
        "cameras": {
            28:  "Vemdalsskalet Skalet Express",
            32:  "Björnrike Idet",
            55:  "Klövsjö Skidområde",
            106: "Gråhogna/Solliften",
            108: "Klövsjö",
            109: "Klövsjö Express Berg",
            31:  "Vemdalsskalet Skalspasset",
            53:  "Björnrike Grizzly",
        },
    },

    # ─────────────────────────────────────────────────────────────────────
    "trysil": {
        "name": "Trysil",
        "slug": "trysil",
        "area_id": "trysil",
        "lifts_url": "https://www.skistar.com/sv/vara-skidorter/trysil/vinter-i-trysil/vader-och-backar/",
        "webcam_base_url": (
            "https://www.skistar.com/en/ski-destinations/trysil/"
            "winter-in-trysil/weather-and-slopes/webcams-trysil/"
        ),
        "weather_areas": {
            # OBS: area_key måste vara "trysil" – "turistsentret" ger HTTP 500
            # snow_name = förväntad rubrik i /Lpv/SnowGraph (ej bekräftad – verifiera mot loggen)
            "trysil":            {"name": "Turistsentret",               "tab_id": 89525, "snow_name": "Turistsenteret"},
            "skihytta":          {"name": "Skihytta",                    "tab_id": 89590, "snow_name": "Skihytta"},
            "hoyfjellssenteret": {"name": "Høyfjellssenteret/Fageråsen", "tab_id": 89526, "snow_name": "Høyfjellssenteret/Fageråsen"},
            "hogegga":           {"name": "Høgegga",                     "tab_id": 89524, "snow_name": "Høgegga"},
        },
        "cameras": {
            144: "Trysilgondolen",
            111: "Eventyr",
            33:  "Høgegga",
            76:  "Skihytta Ekspress topp",
            36:  "Trysil Høyfjellssenter",
            35:  "Toppekspressen dal",
            37:  "Skihytta Ekspress dal",
            39:  "Trysil Turistsenter",
            110: "Toppekspressen Fageråsen",
        },
    },

    # ─────────────────────────────────────────────────────────────────────
    "hemsedal": {
        "name": "Hemsedal",
        "slug": "hemsedal",
        "area_id": "hemsedal",
        "lifts_url": "https://www.skistar.com/sv/vara-skidorter/hemsedal/vinter-i-hemsedal/vader-och-backar/",
        "webcam_base_url": (
            "https://www.skistar.com/en/ski-destinations/hemsedal/"
            "winter-in-hemsedal/weather-and-slopes/webcams-hemsedal/"
        ),
        "weather_areas": {
            # Hemsedal har inget tab-system. Väder hämtas direkt via
            # /Lpv/Forecast?lang=sv&area=hemsedalskisenter utan ?tab=-parameter.
            # area_key bekräftad via data-url i HTML-källan.
            # snow_name = förväntad rubrik i /Lpv/SnowGraph (ej bekräftad – verifiera mot loggen)
            "hemsedalskisenter": {"name": "Hemsedal", "tab_id": None, "snow_name": "Hemsedal Skisenter"},
        },
        "cameras": {
            140: "Lodge Express (F)",
            16:  "Tindenheisen (I)",
            129: "Toppstasjon Totten 2",
            22:  "Baseområdet",
            21:  "SkiStar Lodge",
        },
    },

    # ─────────────────────────────────────────────────────────────────────
    "hammarbybacken": {
        "name": "Hammarbybacken",
        "slug": "hammarbybacken",
        "area_id": "hammarbybacken",
        "webcam_base_url": (
            "https://www.skistar.com/sv/hammarbybacken/"
            "planera/webbkamera-hammarbybacken/"
        ),
        # Hammarbybacken har ingen sida för väder eller liftar.
        # Inga sensor- eller binary_sensor-entiteter skapas för denna ort.
        "weather_areas": {},
        "cameras": {
            137: "Hammarbybacken",
        },
    },
}

# Human-readable labels for the config-flow dropdown
RESORT_OPTIONS: dict[str, str] = {k: v["name"] for k, v in SKISTAR_RESORTS.items()}
