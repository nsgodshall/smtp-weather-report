"""Observed climate data for one station, from the ACIS service NWS offices use (data.rcc-acis.org)."""

from datetime import timedelta

URL = "https://data.rcc-acis.org/StnData"


def number(v):
    """ACIS value -> float. 'M' = missing, 'T' = trace (counts as zero), a letter suffix is a flag."""
    v = str(v).strip()
    if v in ("M", "", "S"):
        return None
    if v == "T":
        return 0.0
    try:
        return float(v.rstrip("ASDT"))
    except ValueError:
        return None


def query(s, body):
    r = s.post(URL, json=body, timeout=45)
    r.raise_for_status()
    out = r.json()
    if "error" in out:
        raise RuntimeError(out["error"])
    return out


def season_start(day):
    """Rain season runs Oct 1 to Sep 30."""
    return f"{day.year if day.month >= 10 else day.year - 1}-10-01"


def records(rows, today):
    """Extremes for today's calendar date from [[date, max, min, rain], ...]. Missing values are skipped."""
    rows = [(int(d[:4]), number(hi), number(lo), number(p)) for d, hi, lo, p in rows if d[5:] == today.strftime("%m-%d") and d < today.isoformat()]
    his = [(v, y) for y, v, _, _ in rows if v is not None]
    los = [(v, y) for y, _, v, _ in rows if v is not None]
    wet = [(v, y) for y, _, _, v in rows if v is not None]
    # ties go to the most recent year
    top = lambda x: max(x, key=lambda t: (t[0], t[1])) if x else None
    bottom = lambda x: min(x, key=lambda t: (t[0], -t[1])) if x else None
    return {
        "since": min((y for y, *_ in rows), default=None),
        "record_high": top(his), "low_max": bottom(his),
        "record_low": bottom(los), "high_min": top(los),
        "record_rain": top(wet),
        "rain_days": sum(v >= 0.01 for v, _ in wet), "rain_years": len(wet),
    }


def report(s, station, today):
    elems = [{"name": n} for n in ("maxt", "mint", "pcpn")]
    out = query(s, {"sid": station, "sdate": "por", "edate": "por", "meta": ["name"], "elems": elems})
    result = {"station": out["meta"]["name"], **records(out["data"], today)}

    yesterday = today - timedelta(days=1)
    normal = [{"name": n, "normal": "1"} for n in ("maxt", "mint", "pcpn")]
    total = {"name": "pcpn", "interval": "dly", "duration": "std", "season_start": "10-01", "reduce": "sum"}
    out = query(s, {
        "sid": station, "sdate": yesterday.isoformat(), "edate": today.isoformat(), "meta": [],
        "elems": elems + normal + [total, {**total, "normal": "1"}],
    })
    keys = ("high", "low", "rain", "normal_high", "normal_low", "normal_rain", "season", "normal_season")
    days = [dict(zip(keys, map(number, r[1:]))) for r in out["data"]]
    result["yesterday"], result["today"] = days[0], days[-1]
    return result
