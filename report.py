"""Builds the report text, laid out like an NWS text product."""

import re
import textwrap
from datetime import datetime, timedelta

import nws

WIDTH = 44  # fits a phone screen without wrapping again
MISSING = "MM"  # NWS convention for missing data
ABBREV = [("Slight", "Slgt"), ("Chance", "Chc"), ("Light", "Lgt"), ("Heavy", "Hvy"), ("Showers", "Shwrs"),
          ("Thunderstorms", "Tstms"), ("Scattered", "Sct"), ("Isolated", "Iso"), ("Mostly", "Msly"),
          ("Partly", "Ptly"), (" then ", "/"), (" And ", "/"), (" and ", "/")]


def wrap(text, indent=""):
    return textwrap.fill(text, WIDTH, initial_indent=indent, subsequent_indent=indent)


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


def heading(title):
    return f"{title.upper()}\n{'-' * len(title)}"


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


def alert_body(a):
    """The useful paragraphs of an alert: what, when, hazard, impact."""
    paras = [re.sub(r"\s+", " ", p).strip() for p in re.split(r"\n\s*\n", a.get("description") or "")]
    keep = [p for p in paras if re.match(r"(\* )?(WHAT|WHEN|IMPACTS?|HAZARD|Until)\b", p)]
    if not keep:
        keep = [textwrap.shorten(" ".join(paras), 320, placeholder=" ...")]
    return [re.sub(r"^\* ", "", p) for p in keep]


def alerts_section(alerts, now, tz):
    out = []
    for a in alerts:
        end = a.get("ends") or a.get("expires")
        until = ""
        if end:
            e = datetime.fromisoformat(end).astimezone(tz)
            day = "TODAY" if e.date() == now.date() else e.strftime("%a %b %-d").upper()
            until = f" UNTIL {clock(e)} {day}"
        out.append(wrap(f"...{a['event'].upper()} IN EFFECT{until}..."))
        out += [wrap(f"* {p}") for p in alert_body(a)]
        out.append("")
    out.append(wrap(f"ALERTS AS OF {clock(now)}. CHECK WEATHER.GOV FOR CHANGES."))
    return "\n".join(out)


def forecast_section(fc, count=4):
    return "\n\n".join(wrap(f".{p['name'].upper()}...{p['detailedForecast']}") for p in fc["periods"][:count])


def extended_section(fc):
    """One line per day: high / following night's low, rain chance, sky."""
    lines = [f"{'DAY':<9} {'HI':>3} {'LO':>3} {'POP':>4}  WEATHER"]
    ps = fc["periods"]
    for i, p in enumerate(ps):
        if not p["isDaytime"]:
            continue
        night = ps[i + 1] if i + 1 < len(ps) else None
        day = datetime.fromisoformat(p["startTime"]).strftime("%a %m/%d").upper()
        pop = max(x["probabilityOfPrecipitation"]["value"] or 0 for x in (p, night) if x)
        lines.append(f"{day:<9} {p['temperature']:>3} {show(night and night['temperature']):>3} {pop:>3}%  {fit(abbreviate(p['shortForecast']), WIDTH - 24)}".rstrip())
    return "\n".join(lines)


def hourly_section(rows):
    lines = [f"{'HR':<3}{'TMP':>4}{'DEW':>4}{'RH':>5}  {'WIND':<10}{'POP':>5}{'RAIN':>6}"]
    for i in range(0, len(rows), 3):
        r, block = rows[i], rows[i:i + 3]
        wind = f"{r['dir']:>3} {show(r['wind'])}" + (f"G{r['gust']}" if r["gust"] and r["wind"] is not None and r["gust"] >= r["wind"] + 8 else "")
        rains = [b["rain"] for b in block if b["rain"] is not None]
        pop = max((b["pop"] for b in block if b["pop"] is not None), default=None)
        lines.append(f"{r['time']:%H} {show(r['temp']):>4}{show(r['dewpoint']):>4}{show(r['humidity']):>4}%  {wind:<10}{show(pop):>4}%{show(sum(rains) if rains else None, '{:.2f}'):>6}")
    lines.append("")
    lines.append(wrap("POP AND RAIN (INCHES) COVER THE 3 HOURS FROM THE TIME SHOWN. RAIN IS SPREAD EVENLY FROM NWS TOTALS OF UP TO 6 HOURS."))
    return "\n".join(lines)


def departure(v, normal):
    return MISSING if v is None or normal is None else f"{v - normal:+.0f}"


def climate_section(c, today, high, low):
    y, t = c["yesterday"], c["today"]
    rec = lambda r, fmt="{:.0f}": MISSING if r is None else f"{fmt.format(r[0])} IN {r[1]}"
    row = lambda a, b, d, e: f"{a:<14}{b:>8}{d:>8}{e:>8}"
    lines = [
        row("", "VALUE", "NORMAL", "DEPART"),
        "YESTERDAY",
        row("  HIGH", show(y["high"]), show(y["normal_high"]), departure(y["high"], y["normal_high"])),
        row("  LOW", show(y["low"]), show(y["normal_low"]), departure(y["low"], y["normal_low"])),
        row("  RAIN", show(y["rain"], "{:.2f}"), show(y["normal_rain"], "{:.2f}"), ""),
        "TODAY FORECAST",
        row("  HIGH", show(high), show(t["normal_high"]), departure(high, t["normal_high"])),
        row("  LOW TONIGHT", show(low), show(t["normal_low"]), departure(low, t["normal_low"])),
        "RAIN SINCE OCT 1",
        row("  THRU YEST", show(y["season"], "{:.2f}"), show(y["normal_season"], "{:.2f}"),
            MISSING if None in (y["season"], y["normal_season"]) else f"{y['season'] - y['normal_season']:+.2f}"),
        "",
        f"RECORDS FOR {today.strftime('%b %-d').upper()} (SINCE {c['since'] or MISSING})",
        f"  RECORD HIGH     {rec(c['record_high'])}",
        f"  COOLEST HIGH    {rec(c['low_max'])}",
        f"  RECORD LOW      {rec(c['record_low'])}",
        f"  WARMEST LOW     {rec(c['high_min'])}",
        f"  MOST RAIN       {rec(c['record_rain'], '{:.2f}')}",
    ]
    if c["rain_years"]:
        lines.append(f"  RAINED ON       {c['rain_days']} OF {c['rain_years']} YEARS ({c['rain_days'] / c['rain_years']:.0%})")
    return "\n".join(lines)


def sun_section(pt):
    a = pt["astronomicalData"]
    rise, down = (datetime.fromisoformat(a[k]) for k in ("sunrise", "sunset"))
    length = int((down - rise).total_seconds() // 60)
    return f"SUNRISE  {clock(rise)}\nSUNSET   {clock(down)}\nDAYLIGHT {length // 60}H {length % 60:02d}M"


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
