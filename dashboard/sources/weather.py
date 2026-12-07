"""Today's weather in the home town from Open-Meteo (free, no key; only the town's coordinates are sent)."""
from __future__ import annotations

from datetime import date, datetime
from typing import Any

from .. import config
from ..http import Fetch, request_json
from ..models import DayWx, Forecast, HourWx, Weather

API = "https://api.open-meteo.com/v1/forecast"
RAIN_CHANCE = 50  # % per hour that counts as "rain"
DAY_HOURS = range(8, 22)

# WMO weather codes -> (emoji, Russian word)
CODES: tuple[tuple[range, str, str], ...] = (
    (range(0, 1), "☀️", "ясно"),
    (range(1, 3), "🌤", "переменная облачность"),
    (range(3, 4), "☁️", "пасмурно"),
    (range(45, 49), "🌫", "туман"),
    (range(51, 58), "🌦", "морось"),
    (range(61, 68), "🌧", "дождь"),
    (range(71, 78), "🌨", "снег"),
    (range(80, 83), "🌦", "ливни"),
    (range(85, 87), "🌨", "снегопад"),
    (range(95, 100), "⛈", "гроза"),
)


def describe(code: int) -> tuple[str, str]:
    for codes, icon, word in CODES:
        if code in codes:
            return icon, word
    return "🌡", "погода"


class WeatherSource:
    name = "Погода"

    def __init__(self, fetch: Fetch = request_json):
        self._fetch = fetch

    def fetch(self, now: datetime) -> Weather:
        lat, lon = config.HOME_COORDS
        data: dict[str, Any] = self._fetch("GET", API, params={
            "latitude": lat,
            "longitude": lon,
            "daily": "weather_code,temperature_2m_max,temperature_2m_min,wind_speed_10m_max",
            "hourly": "temperature_2m,precipitation_probability,weather_code,is_day",
            "timezone": "Europe/London",
            "forecast_days": 2,
        })
        daily = data["daily"]
        h = data.get("hourly", {})
        times = h.get("time", [])
        today = (daily.get("time") or [times[0][:10] if times else ""])[0]
        n = len(times)

        def col(name: str) -> list[Any]:
            values = list(h.get(name) or [])
            return values + [None] * (n - len(values))

        rain = tuple(
            int(t[11:13])
            for t, p in zip(times, col("precipitation_probability"))
            if t.startswith(today) and p is not None and p >= RAIN_CHANCE and int(t[11:13]) in DAY_HOURS
        )
        hours = tuple(
            HourWx(int(t[11:13]), float(temp), int(p or 0), int(c or 0), 0 if t.startswith(today) else 1, d == 0)
            for t, temp, p, c, d in zip(times, col("temperature_2m"), col("precipitation_probability"),
                                        col("weather_code"), col("is_day"))
            if temp is not None
        )
        return Weather(
            low=float(daily["temperature_2m_min"][0]),
            high=float(daily["temperature_2m_max"][0]),
            code=int(daily["weather_code"][0]),
            rain_hours=rain,
            wind_max=float(daily["wind_speed_10m_max"][0] or 0),
            hours=hours,
        )

    def forecast(self, now: datetime, days: int = 5) -> Forecast:
        """Today's hours and `days` days (1-7) from today."""
        lat, lon = config.HOME_COORDS
        data: dict[str, Any] = self._fetch("GET", API, params={
            "latitude": lat,
            "longitude": lon,
            "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,wind_speed_10m_max",
            "hourly": "temperature_2m,precipitation_probability,weather_code",
            "timezone": "Europe/London",
            "forecast_days": max(1, min(7, days)),
        })
        d, h = data["daily"], data.get("hourly", {})
        day_list = tuple(
            DayWx(date.fromisoformat(t), float(lo), float(hi), int(c or 0), int(r or 0), float(w or 0))
            for t, lo, hi, c, r, w in zip(d["time"], d["temperature_2m_min"], d["temperature_2m_max"],
                                          d["weather_code"], d["precipitation_probability_max"], d["wind_speed_10m_max"])
        )
        today = day_list[0].day.isoformat() if day_list else ""
        hours = tuple(
            HourWx(int(t[11:13]), float(temp), int(r or 0), int(c or 0))
            for t, temp, r, c in zip(h.get("time", []), h.get("temperature_2m", []),
                                     h.get("precipitation_probability", []), h.get("weather_code", []))
            if t.startswith(today) and temp is not None
        )
        return Forecast(day_list, hours)


def _deg(t: float) -> str:
    n = round(t)
    return f"+{n}" if n > 0 else str(n)


def _spans(hours: tuple[int, ...]) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    for h in hours:
        if spans and h == spans[-1][1] + 1:
            spans[-1] = (spans[-1][0], h)
        else:
            spans.append((h, h))
    return spans


def weather_line(w: Weather) -> str:
    """One plain sentence: '🌧 +4…+8°, дождь с 13 до 17, ветер до 40 км/ч'. Not HTML-escaped (no user text)."""
    icon, word = describe(w.code)
    parts = [f"{icon} {_deg(w.low)}…{_deg(w.high)}°"]
    spans = _spans(w.rain_hours)
    if spans:
        when = ", ".join(f"с {a} до {b + 1}" for a, b in spans[:2])
        parts.append(f"дождь {when}")
    else:
        parts.append(word)
    if w.wind_max >= 30:
        parts.append(f"ветер до {round(w.wind_max)} км/ч")
    return ", ".join(parts)
