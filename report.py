"""Builds the report text, laid out like an NWS text product."""

import re
from datetime import datetime, timedelta, timezone

import nws

WIDTH = 44  # fits a phone screen without wrapping again
MISSING = "MM"  # NWS convention for missing data
ABBREV = [("Slight", "Slgt"), ("Chance", "Chc"), ("Light", "Lgt"), ("Heavy", "Hvy"), ("Showers", "Shwrs"),
          ("Thunderstorms", "Tstms"), ("Scattered", "Sct"), ("Isolated", "Iso"), ("Mostly", "Msly"),
          ("Partly", "Ptly"), (" then ", "/"), (" And ", "/"), (" and ", "/")]


def clock(dt):
    """500 AM, the way NWS writes it."""
    return dt.strftime("%I%M %p").lstrip("0")


def show(v, fmt="{:.0f}"):
    return MISSING if v is None else fmt.format(v)


def abbreviate(text):
    for a, b in ABBREV:
        text = text.replace(a, b)
    return text


def fit(text, width):
    """Shorten at a / or a space, never mid-word."""
    while len(text) > width:
        cut = max(text.rfind("/"), text.rfind(" "))
        if cut < 1:
            return text[:width]
        text = text[:cut]
    return text


def hourly_rows(periods, grid, tz, now, hours=24):
    """One dict per hour from the current hour on, combining the hourly forecast and the grid."""
    start = now.replace(minute=0, second=0, microsecond=0)
    rows = []
    for p in periods:
        t = datetime.fromisoformat(p["startTime"]).astimezone(tz)
        if not start <= t < start + timedelta(hours=hours):
            continue
        speeds = [int(x) for x in re.findall(r"\d+", p["windSpeed"] or "")]
        layer = lambda k: grid.get(k) or {"values": []}
        rows.append({
            "time": t,
            "temp": p["temperature"],
            "dewpoint": nws.fahrenheit(p["dewpoint"]["value"]),
            "humidity": p["relativeHumidity"]["value"],
            "wind": max(speeds) if speeds else None,
            "dir": p["windDirection"] or "",
            "gust": nws.mph(nws.at(layer("windGust"), t)),
            "pop": p["probabilityOfPrecipitation"]["value"],
            "rain": nws.rain_inches(layer("quantitativePrecipitation"), t, t + timedelta(hours=1)),
            "sky": p["shortForecast"],
        })
    return rows


def days(fc, grid, tz, now):
    """One dict per forecast day: high, following night's low, rain chance, rain by calendar day (today: from this hour)."""
    # from the top of the hour, like hourly_rows, so the two rain totals agree
    hour = now.replace(minute=0, second=0, microsecond=0)
    out, ps = [], fc["periods"]
    for i, p in enumerate(ps):
        if not p["isDaytime"]:
            continue
        night = ps[i + 1] if i + 1 < len(ps) else None
        date = datetime.fromisoformat(p["startTime"]).astimezone(tz).date()
        start = datetime(date.year, date.month, date.day, tzinfo=tz)
        end = datetime.combine(date + timedelta(days=1), start.timetz())
        rain = None
        if grid and grid.get("quantitativePrecipitation"):
            # compare in UTC so days with a clock change come out right
            rain = nws.rain_inches(grid["quantitativePrecipitation"], max(start, hour).astimezone(timezone.utc), end.astimezone(timezone.utc))
        pops = [x["probabilityOfPrecipitation"]["value"] for x in (p, night) if x]
        out.append({"date": date, "high": p["temperature"], "low": night and night["temperature"],
                    "pop": max((v or 0 for v in pops), default=0), "rain": rain, "sky": p["shortForecast"]})
    return out


def outlook_table(week):
    """The 7-day graph as text, for mail programs that show no images."""
    lines = [f"{'DAY':<9} {'HI':>3} {'LO':>3} {'POP':>4}  WEATHER"]
    for d in week:
        day = f"{d['date']:%a %m/%d}".upper()
        lines.append(f"{day:<9} {d['high']:>3} {show(d['low']):>3} {d['pop']:>3}%  {fit(abbreviate(d['sky']), WIDTH - 24)}".rstrip())
    return "\n".join(lines)


def today_numbers(fc, rows, now):
    """(high, low tonight, peak rain chance, rain through midnight) for the subject line and climate table."""
    day = next((p for p in fc["periods"] if p["isDaytime"]), None)
    if day and datetime.fromisoformat(day["startTime"]).date() != now.date():
        day = None
    after = fc["periods"].index(day) + 1 if day else 0
    night = next((p for p in fc["periods"][after:] if not p["isDaytime"]), None)
    today = [r for r in rows if r["time"].date() == now.date()]
    pops = [r["pop"] for r in today if r["pop"] is not None]
    rain = [r["rain"] for r in today if r["rain"] is not None]
    return (day and day["temperature"], night and night["temperature"], max(pops, default=None), sum(rain) if rain else None)


def subject(now, numbers, alerts):
    high, low, pop, rain = numbers
    s = f"Weather {now.strftime('%a %-m/%-d')}: {show(high)}/{show(low)}"
    if pop:
        s += f", rain {pop}%"
        if rain and rain >= 0.01:
            s += f" {rain:.2f} in"
    if alerts is None:
        s += " - ALERTS UNAVAILABLE"
    elif alerts:
        s += " - " + ", ".join(dict.fromkeys(a["event"].upper() for a in alerts[:2]))
        more = len({a["event"] for a in alerts} - {a["event"] for a in alerts[:2]})
        s += f" +{more}" if more else ""
    return s


def summary(numbers, rows, pt):
    """The day in two lines."""
    high, low, pop, rain = numbers
    gust = max((r["gust"] for r in rows if r["gust"] is not None), default=None)
    lines = [f"HI {show(high)}  LO {show(low)}  RAIN {show(pop)}% {show(rain, '{:.2f}')} IN  GUST {show(gust)}"]
    if pt:
        rise, down = (datetime.fromisoformat(pt["astronomicalData"][k]) for k in ("sunrise", "sunset"))
        lines.append(f"SUN {clock(rise)} - {clock(down)}")
    return "\n".join(lines)


def alert_lines(alerts, now, tz):
    """One line per alert."""
    out = []
    for a in alerts:
        end = a.get("ends") or a.get("expires")
        until = ""
        if end:
            e = datetime.fromisoformat(end).astimezone(tz)
            until = f" TIL {clock(e)}" + ("" if e.date() == now.date() else f" {e:%a}".upper())
        out.append(f"{a['event'].upper()}{until}")
    return "\n".join(dict.fromkeys(out))


def climate_table(c, today, high, low, rain):
    y, t = c["yesterday"], c["today"]
    row = lambda name, a, b, n, r, f: f"{name:<5}{show(a, f):>6}{show(b, f):>6}{show(n, f):>6}  " + (MISSING if r is None else f"{f.format(r[0])} ({r[1]})")
    lines = [
        f"{today.strftime('%b %-d').upper():<7}YEST  FCST  NORM  RECORD",
        row("HIGH", y["high"], high, t["normal_high"], c["record_high"], "{:.0f}"),
        row("LOW", y["low"], low, t["normal_low"], c["record_low"], "{:.0f}"),
        row("RAIN", y["rain"], rain, t["normal_rain"], c["record_rain"], "{:.2f}"),
        f"RAIN SINCE OCT 1  {show(y['season'], '{:.2f}')}  NORMAL {show(y['normal_season'], '{:.2f}')}",
    ]
    return "\n".join(lines)
