"""
TERRA-CORE Weather API Service
Fetches real rainfall data from Open-Meteo (free, no API key required).
"""

import logging
from datetime import datetime, timedelta

import requests

from config import OPEN_METEO_API_URL, DEFAULT_RAINFALL_MM

logger = logging.getLogger(__name__)


class WeatherService:
    """Fetches rainfall data from Open-Meteo's free historical weather API.

    The Crop Recommendation dataset uses average monthly rainfall in mm.
    This service fetches the last year of daily precipitation and derives
    the average monthly value to match the dataset's feature distribution.
    """

    def __init__(self):
        self._cache = {}                                # (lat_r, lng_r) → (ts, value)
        self._cache_duration = timedelta(hours=24)

    def get_rainfall(self, lat, lng):
        """Fetch estimated average monthly rainfall for given coordinates.

        Uses Open-Meteo's historical archive API to compute the average
        monthly precipitation from the past 365 days.

        Results are cached for 24 hours per coordinate (rounded to 2 decimals).

        Args:
            lat: Latitude (-90 to 90).
            lng: Longitude (-180 to 180).

        Returns:
            float: Estimated average monthly rainfall in mm.
                   Falls back to DEFAULT_RAINFALL_MM on any failure.
        """
        cache_key = (round(lat, 2), round(lng, 2))

        # Cache hit?
        if cache_key in self._cache:
            cached_time, cached_value = self._cache[cache_key]
            if datetime.now() - cached_time < self._cache_duration:
                logger.debug("Rainfall cache hit for %s: %.1f mm", cache_key, cached_value)
                return cached_value

        try:
            end_date = datetime.now() - timedelta(days=5)   # API may lag a few days
            start_date = end_date - timedelta(days=365)

            params = {
                'latitude':   lat,
                'longitude':  lng,
                'start_date': start_date.strftime('%Y-%m-%d'),
                'end_date':   end_date.strftime('%Y-%m-%d'),
                'daily':      'precipitation_sum',
                'timezone':   'auto',
            }

            response = requests.get(OPEN_METEO_API_URL, params=params, timeout=10)
            response.raise_for_status()
            data = response.json()

            daily_precip = data.get('daily', {}).get('precipitation_sum', [])
            valid_values = [v for v in daily_precip if v is not None]

            if not valid_values:
                logger.warning("No valid precipitation data for (%.2f, %.2f)", lat, lng)
                return DEFAULT_RAINFALL_MM

            annual_total = sum(valid_values)
            monthly_avg = annual_total / 12.0

            self._cache[cache_key] = (datetime.now(), monthly_avg)

            logger.info(
                "Rainfall for (%.2f, %.2f): annual=%.1f mm, monthly_avg=%.1f mm",
                lat, lng, annual_total, monthly_avg,
            )
            return monthly_avg

        except requests.exceptions.Timeout:
            logger.warning("Weather API timeout for (%.2f, %.2f)", lat, lng)
        except requests.exceptions.ConnectionError:
            logger.warning("No internet for weather API, using default rainfall")
        except requests.exceptions.HTTPError as e:
            logger.warning("Weather API HTTP error: %s", e)
        except Exception as e:
            logger.exception("Unexpected weather API error: %s", e)

        return DEFAULT_RAINFALL_MM
