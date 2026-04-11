"""SkiStar scrapers package."""
from .cameras import CamerasScraper
from .lifts import LiftScraper
from .slopes import SlopesScraper
from .weather import WeatherScraper

__all__ = ["CamerasScraper", "LiftScraper", "SlopesScraper", "WeatherScraper"]
