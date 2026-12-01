"""National Weather Service data (api.weather.gov)."""

import re
from datetime import datetime, timedelta

import requests
from requests.adapters import HTTPAdapter, Retry

API = "https://api.weather.gov"
PT = re.compile(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?)?$")


def session():
    s = requests.Session()
    s.headers["User-Agent"] = "weather-report-script/2.0"
    retry = Retry(
        total=4,
        backoff_factor=2,
        status_forcelist=[429, 500, 502, 503, 504],
        allowed_methods=["GET", "POST"],
    )
    s.mount("https://", HTTPAdapter(max_retries=retry))
    return s


def get(s, url):
    r = s.get(url, timeout=20)
    r.raise_for_status()
    return r.json()


def point(s, lat, lon):
    # the API wants at most 4 decimals and no trailing zeros
    return get(s, f"{API}/points/{float(lat):g},{float(lon):g}")["properties"]


def forecast(s, pt):
    return get(s, pt["forecast"])["properties"]


def hourly(s, pt):
    return get(s, pt["forecastHourly"])["properties"]["periods"]


def grid(s, pt):
    return get(s, pt["forecastGridData"])["properties"]


def alerts(s, lat, lon):
    data = get(s, f"{API}/alerts/active?point={float(lat):g},{float(lon):g}")
    rank = ["Extreme", "Severe", "Moderate", "Minor", "Unknown"]
    out = [f["properties"] for f in data["features"]]
    return sorted(out, key=lambda a: rank.index(a["severity"]) if a["severity"] in rank else 9)


def discussion(s, office):
    """The forecaster's synopsis: (issued, text), or None if the product has none."""
    newest = get(s, f"{API}/products/types/AFD/locations/{office}")["@graph"][0]
    text = get(s, newest["@id"])["productText"]
    return datetime.fromisoformat(newest["issuanceTime"]), synopsis(text)


def synopsis(text):
    m = re.search(r"^\.SYNOPSIS\.{3}[^\n]*\n(.*?)(?=^&&|^\.[A-Z])", text, re.S | re.M)
    return re.sub(r"\s+", " ", m[1]).strip() if m else None


def spans(layer):
    """Yield (start, end, value) for a gridpoint layer, whose times look like 2026-12-01T12:00:00+00:00/PT6H."""
    for v in layer["values"]:
        start, dur = v["validTime"].split("/")
        d, h, m = (int(x or 0) for x in PT.match(dur).groups())
        start = datetime.fromisoformat(start)
        yield start, start + timedelta(days=d, hours=h, minutes=m), v["value"]


def at(layer, when):
    """Value of a gridpoint layer at a moment, or None."""
    for start, end, value in spans(layer):
        if start <= when < end:
            return value
    return None


def rain_inches(layer, start, end):
    """Rain between two times. NWS gives totals for blocks of up to 6 h; they are spread evenly. None if uncovered."""
    total, covered = 0.0, timedelta()
    for a, b, mm in spans(layer):
        lap = min(b, end) - max(a, start)
        if lap > timedelta() and mm is not None:
            total += mm / 25.4 * (lap / (b - a))
            covered += lap
    return total if covered >= (end - start) * 0.5 else None


def mph(kmh):
    return None if kmh is None else round(kmh / 1.609344)


def fahrenheit(c):
    return None if c is None else round(c * 9 / 5 + 32)
