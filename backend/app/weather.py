"""Weather and place lookup through Open-Meteo, which is free and needs no key.

Every request goes through `_get_json`, which the tests replace so they never
reach the network.
"""
from datetime import date

import httpx

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
TIMEOUT_SECONDS = 10
# Open-Meteo forecasts this many days ahead
MAX_FORECAST_DAYS = 16


class WeatherError(Exception):
    pass


def _get_json(url: str, params: dict) -> dict:
    try:
        response = httpx.get(url, params=params, timeout=TIMEOUT_SECONDS)
        response.raise_for_status()
        return response.json()
    except (httpx.HTTPError, ValueError) as error:
        raise WeatherError(str(error)) from error


def condition_for(code: int | None) -> str:
    """Weather code to "clear", "cloudy", "rain" or "snow", matching frontend/src/lib/weather.ts.
    Codes: https://open-meteo.com/en/docs"""
    if code is None:
        return "cloudy"
    if 71 <= code <= 77 or code in (85, 86):
        return "snow"
    if 51 <= code <= 67 or 80 <= code <= 82 or code >= 95:
        return "rain"
    return "clear" if code <= 1 else "cloudy"


def geocode(name: str) -> dict | None:
    """Best match for a place name: {"name", "latitude", "longitude", "country", "timezone"}."""
    data = _get_json(GEOCODING_URL, {"name": name, "count": 1, "language": "en", "format": "json"})
    results = data.get("results") or []
    if not results:
        return None
    place = results[0]
    return {
        "name": place.get("name", name),
        "latitude": place["latitude"],
        "longitude": place["longitude"],
        "country": place.get("country"),
        "timezone": place.get("timezone"),
    }


def current_weather(latitude: float, longitude: float) -> dict:
    """{"temperature": Celsius, "condition": ...}, the shape the suggestion service takes."""
    data = _get_json(FORECAST_URL, {
        # About 1 km of precision is plenty, and shares less about the user
        "latitude": round(latitude, 2),
        "longitude": round(longitude, 2),
        "current": "temperature_2m,weather_code",
    })
    current = data.get("current") or {}
    return {
        "temperature": current.get("temperature_2m"),
        "condition": condition_for(current.get("weather_code")),
    }


def daily_forecast(latitude: float, longitude: float, start: date, end: date) -> list[dict]:
    """One entry per day in [start, end] that Open-Meteo covers:
    {"date": "YYYY-MM-DD", "temp_max", "temp_min", "condition", "precipitation_probability"}.
    Days past the forecast horizon are left out."""
    data = _get_json(FORECAST_URL, {
        "latitude": round(latitude, 2),
        "longitude": round(longitude, 2),
        "daily": "temperature_2m_max,temperature_2m_min,weather_code,precipitation_probability_max",
        "timezone": "auto",
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
    })
    daily = data.get("daily") or {}
    days = []
    for index, day in enumerate(daily.get("time") or []):
        def value(key):
            values = daily.get(key) or []
            return values[index] if index < len(values) else None
        days.append({
            "date": day,
            "temp_max": value("temperature_2m_max"),
            "temp_min": value("temperature_2m_min"),
            "condition": condition_for(value("weather_code")),
            "precipitation_probability": value("precipitation_probability_max"),
        })
    return days
