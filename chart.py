"""24-hour chart in the style of the NWS hourly weather graph."""

import io

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
from matplotlib.ticker import MaxNLocator, MultipleLocator

plt.rcParams.update({"font.family": "monospace", "font.size": 11})


def draw(rows, tz, title):
    """rows: dicts with time, temp, dewpoint, wind, gust, pop, rain (from report.hourly_rows). Returns PNG bytes."""
    t = [r["time"] for r in rows]
    col = lambda k: [float("nan") if r[k] is None else r[k] for r in rows]
    fig, (a, b, c) = plt.subplots(3, 1, figsize=(7.2, 7.6), sharex=True, height_ratios=[3, 2, 2])

    a.plot(t, col("temp"), color="#c00000", marker="o", ms=3.5, label="Temperature")
    a.plot(t, col("dewpoint"), color="#007000", marker="o", ms=2.5, lw=1, label="Dewpoint")
    a.set_ylabel("deg F")
    a.yaxis.set_major_locator(MultipleLocator(5))
    top = max(range(len(rows)), key=lambda i: rows[i]["temp"])
    low = min(range(len(rows)), key=lambda i: rows[i]["temp"])
    for i, dy in ((top, 8), (low, -16)):
        a.annotate(str(rows[i]["temp"]), (t[i], rows[i]["temp"]), xytext=(0, dy), textcoords="offset points", ha="center", color="#c00000", weight="bold")
    a.margins(y=0.2)

    b.plot(t, col("wind"), color="#7a3fa0", marker="o", ms=2.5, label="Wind")
    b.plot(t, col("gust"), color="#7a3fa0", ls=":", marker="x", ms=4, lw=1, label="Gust")
    b.set_ylabel("mph")
    b.set_ylim(0, max([20] + [r[k] * 1.25 for r in rows for k in ("wind", "gust") if r[k] is not None]))

    rain = [r["rain"] or 0 for r in rows]
    c.bar(t, rain, width=1 / 24, align="edge", color="#3a6fd8", edgecolor="white", lw=0.5, label="Rain (in/hr)")
    c.set_ylabel("in/hr")
    if all(r["rain"] is None for r in rows):
        c.text(0.5, 0.5, "RAIN AMOUNT UNAVAILABLE", transform=c.transAxes, ha="center", va="center")
    c.set_ylim(0, max(0.1, max(rain) * 1.3))
    c.yaxis.set_major_locator(MaxNLocator(4))
    p = c.twinx()
    p.plot(t, col("pop"), color="#8a5a00", marker="o", ms=2.5, lw=1, label="Chance (%)")
    p.set_ylim(0, 105)
    p.set_yticks([0, 25, 50, 75, 100])
    p.set_ylabel("%", rotation=0, labelpad=8)

    c.xaxis.set_major_locator(mdates.HourLocator(byhour=range(0, 24, 3), tz=tz))
    c.xaxis.set_minor_locator(mdates.HourLocator(tz=tz))
    c.xaxis.set_major_formatter(mdates.DateFormatter("%H", tz=tz))
    c.set_xlabel("Hour (local)")
    for ax in (a, b, c):
        ax.grid(True, ls="--", lw=0.5, color="#b0b0b0")
        ax.set_axisbelow(True)
        for m in [x for x in t if x.hour == 0]:
            ax.axvline(m, color="black", lw=0.8)
    h, l = c.get_legend_handles_labels()
    h2, l2 = p.get_legend_handles_labels()
    for ax, args in ((a, ()), (b, ()), (c, (h + h2, l + l2))):
        ax.legend(*args, loc="lower left", bbox_to_anchor=(0, 1), ncols=2, fontsize=9, frameon=False, borderaxespad=0.1)
    fig.suptitle(title, fontsize=12, weight="bold")
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=110)
    plt.close(fig)
    return buf.getvalue()
