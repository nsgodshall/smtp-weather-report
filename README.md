# Weather report

Emails a daily weather report laid out like an NWS text product.

    python main.py                    # send it
    python main.py --preview preview  # write report.html / report.txt / chart.png, send nothing
    python -m unittest

`.env`: `LAT`, `LONG`, `TZ`, `SENDER_EMAIL`, `SENDER_PASS` (Gmail app password), `TARGET_EMAIL`,
and optionally `CLIMATE_STATION` (ACIS station id, default `BUR`) and `PLACE` (heading; default is the nearest city).

Any source can fail without stopping the email: its section says UNAVAILABLE, and the error goes to stderr.
