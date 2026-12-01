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


def build(lat, lon, tz, station, now=None):
    """Returns (subject, parts, chart_png)."""
    now = now or datetime.now(tz)
    s = nws.session()
    pt = attempt("point", nws.point, s, lat, lon)
    alerts = attempt("alerts", nws.alerts, s, lat, lon)
    fc = attempt("forecast", nws.forecast, s, pt) if pt else None
    periods = attempt("hourly", nws.hourly, s, pt) if pt else None
    grid = attempt("grid", nws.grid, s, pt) if pt else None
    afd = attempt("discussion", nws.discussion, s, pt["gridId"]) if pt else None
    clim = attempt("climate", climate.report, s, station, now.date())

    rows = (attempt("rows", report.hourly_rows, periods, grid or {}, tz, now) if periods else None) or []
    numbers = (attempt("numbers", report.today_numbers, fc, rows, now) if fc else None) or (None,) * 4
    png = attempt("chart", chart.draw, rows, tz, f"NEXT 24 HOURS FROM {report.clock(now)} {now:%a %b} {now.day}".upper()) if rows else None

    city = "LOCAL AREA"
    if pt:
        loc = pt["relativeLocation"]["properties"]
        city = f"{loc['city']} {loc['state']}".upper()
    parts = [("text", f"DAILY WEATHER REPORT\n{city}\n{report.clock(now)} {now:%Z %a %b} {now.day} {now.year}".upper())]

    if alerts is None:
        parts.append(("alert", report.wrap("...ALERT STATUS UNAVAILABLE. CHECK WEATHER.GOV...")))
    elif alerts:
        body = attempt("alert text", report.alerts_section, alerts, now, tz)
        parts.append(("alert", body or "\n".join(f"...{a['event'].upper()} IN EFFECT..." for a in alerts)))
    else:
        parts.append(("text", f"NO ACTIVE WATCHES, WARNINGS OR ADVISORIES AS OF {report.clock(now)}"))

    def add(title, available, fn, *args):
        text = attempt(title, fn, *args) if available else None
        parts.append(("text", report.heading(title) + "\n" + (text or "DATA UNAVAILABLE")))

    add("Forecast", fc, report.forecast_section, fc)
    add("Next 24 hours", rows, report.hourly_section, rows)
    if png:
        parts.append(("chart", ""))
    add("Extended", fc, report.extended_section, fc)
    if afd and afd[1]:
        parts.append(("text", report.heading("Forecaster synopsis") + "\n" + report.wrap(afd[1])))
    add("Climate" + (f" - {clim['station']}" if clim else ""), clim, report.climate_section, clim, now.date(), numbers[0], numbers[1])
    add("Sun", pt, report.sun_section, pt)

    foot = "MM = MISSING. NORMALS ARE 1991-2020.\nSOURCES: NWS " + (pt["gridId"] + " " if pt else "") + "(WEATHER.GOV), NOAA ACIS"
    if fc:
        issued = datetime.fromisoformat(fc["updateTime"]).astimezone(tz)
        foot += f"\nFORECAST UPDATED {report.clock(issued)} {issued:%a %b} {issued.day}".upper()
    parts.append(("text", foot + "\n$$"))
    return report.subject(now, numbers, alerts), parts, png


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--preview", metavar="DIR", help="write report.html, report.txt and chart.png to DIR; send nothing")
    args = ap.parse_args()
    env = os.environ
    subject, parts, png = build(env["LAT"], env["LONG"], ZoneInfo(env.get("TZ", "America/Los_Angeles")), env.get("CLIMATE_STATION", "BUR"))

    if args.preview:
        out = pathlib.Path(args.preview)
        out.mkdir(parents=True, exist_ok=True)
        src = "data:image/png;base64," + base64.b64encode(png).decode() if png else None
        (out / "report.html").write_text(mailer.to_html(parts, src))
        (out / "report.txt").write_text(f"Subject: {subject}\n\n" + mailer.to_text(parts))
        if png:
            (out / "chart.png").write_bytes(png)
        print(f"Wrote preview to {out}")
        return
    msg = mailer.build(subject, parts, png, env["SENDER_EMAIL"], env["TARGET_EMAIL"])
    mailer.send(msg, env["SENDER_EMAIL"], env["SENDER_PASS"])
    print(f"{datetime.now():%F %T} sent: {subject}")


if __name__ == "__main__":
    main()
