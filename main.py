"""Daily weather report. `main.py` emails it; `main.py --preview DIR` writes it to files instead."""

import argparse
import base64
import os
import pathlib
import sys
import traceback
from datetime import datetime
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

import chart
import climate
import mailer
import nws
import report

load_dotenv()


def attempt(name, fn, *args):
    """Run one data source. A failure is logged and returns None, so it can never block the email."""
    try:
        return fn(*args)
    except Exception:
        print(f"{name} failed:\n{traceback.format_exc()}", file=sys.stderr)
        return None


def build(lat, lon, tz, station, now=None, place=None):
    """Returns (subject, parts, images)."""
    now = now or datetime.now(tz)
    s = nws.session()
    pt = attempt("point", nws.point, s, lat, lon)
    alerts = attempt("alerts", nws.alerts, s, lat, lon)
    fc = attempt("forecast", nws.forecast, s, pt) if pt else None
    periods = attempt("hourly", nws.hourly, s, pt) if pt else None
    grid = attempt("grid", nws.grid, s, pt) if pt else None
    clim = attempt("climate", climate.report, s, station, now.date())

    rows = (attempt("rows", report.hourly_rows, periods, grid or {}, tz, now) if periods else None) or []
    numbers = (attempt("numbers", report.today_numbers, fc, rows, now) if fc else None) or (None,) * 4
    week = (attempt("days", report.days, fc, grid, tz, now) if fc else None) or []
    images = {}
    images["24-hour"] = attempt("chart", chart.draw, rows, tz, f"NEXT 24 HOURS FROM {report.clock(now)} {now:%a %b} {now.day}".upper()) if rows else None
    images["7-day"] = attempt("week chart", chart.week, week, (clim or {}).get("normals", {}), "NEXT 7 DAYS") if week else None
    images = {k: v for k, v in images.items() if v}

    city = place.upper() if place else "LOCAL AREA"
    if pt and not place:
        loc = pt["relativeLocation"]["properties"]
        city = f"{loc['city']} {loc['state']}".upper()
    head = f"{city}  {report.clock(now)} {now:%Z %a %b} {now.day}".upper()
    brief = attempt("summary", report.summary, numbers, rows, pt)
    parts = [("text", "\n".join(x for x in (head, brief) if x))]

    if alerts is None:
        parts.append(("alert", "ALERT STATUS UNAVAILABLE"))
    elif alerts:
        body = attempt("alert text", report.alert_lines, alerts, now, tz)
        parts.append(("alert", body or "\n".join(a["event"].upper() for a in alerts)))

    parts.append(("chart", "24-hour") if "24-hour" in images else ("text", "24-HOUR GRAPH UNAVAILABLE"))
    if "7-day" in images:
        parts.append(("chart", "7-day"))

    def add(title, available, fn, *args):
        parts.append(("text", (attempt(title, fn, *args) if available else None) or f"{title} UNAVAILABLE"))

    # the graph already shows the outlook; the table is for the plain-text copy, or if the graph failed
    table = (attempt("OUTLOOK", report.outlook_table, week) if week else None) or "OUTLOOK UNAVAILABLE"
    parts.append(("plain" if "7-day" in images else "text", table))
    add("CLIMATE", clim, report.climate_table, clim, now.date(), numbers[0], numbers[1], numbers[3])
    parts.append(("text", ("NO ALERTS. " if alerts == [] else "") + "MM=MISSING\n$$"))
    return report.subject(now, numbers, alerts), parts, images


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--preview", metavar="DIR", help="write report.html, report.txt and the graphs to DIR; send nothing")
    args = ap.parse_args()
    env = os.environ
    subject, parts, images = build(env["LAT"], env["LONG"], ZoneInfo(env.get("TZ", "America/Los_Angeles")), env.get("CLIMATE_STATION", "BUR"), place=env.get("PLACE"))

    if args.preview:
        out = pathlib.Path(args.preview)
        out.mkdir(parents=True, exist_ok=True)
        src = lambda name: "data:image/png;base64," + base64.b64encode(images[name]).decode()
        (out / "report.html").write_text(mailer.to_html(parts, src))
        (out / "report.txt").write_text(f"Subject: {subject}\n\n" + mailer.to_text(parts))
        for name, png in images.items():
            (out / f"{name}.png").write_bytes(png)
        print(f"Wrote preview to {out}")
        return
    msg = mailer.build(subject, parts, images, env["SENDER_EMAIL"], env["TARGET_EMAIL"])
    mailer.send(msg, env["SENDER_EMAIL"], env["SENDER_PASS"])
    print(f"{datetime.now():%F %T} sent: {subject}")


if __name__ == "__main__":
    main()
