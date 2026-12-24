"""Screenshot a Grafana dashboard or one panel from the local soak stack.

Uses a Chromium browser (Edge or Chrome) in headless mode against Grafana's
kiosk view, then optionally crops the result with Pillow (pip install pillow).

Examples:
    # whole Production Monitoring dashboard over the last 24 hours
    python screenshot.py edqq6je4aevb4b --height 6000 --out shots/monitoring.png

    # one panel, by its id in the dashboard JSON
    python screenshot.py salesforce-auditing --panel 89 --from now-24h --out shots/success-rate.png

    # a fixed window in local time (or give an offset, e.g. 2026-12-24T12:00Z)
    python screenshot.py edqq6je4aevb4b --from 2026-12-24T07:00 --to 2026-12-24T17:00 --out shots/day.png

    # a band of a full-page capture (top, bottom in pixels)
    python screenshot.py feya5pwtlxxc0d --height 1400 --crop 130 1230 --out shots/health-check.png

Dashboard uids: edqq6je4aevb4b (Production Monitoring), salesforce-auditing
(Auditing), feya5pwtlxxc0d (Tech Debt). Headless Chromium won't render a
window narrower than about 500px, so check phone layouts some other way.
"""

import argparse
import datetime
import os
import pathlib
import shutil
import subprocess
import sys

CANDIDATES = [
    os.environ.get("BROWSER", ""),
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "google-chrome",
    "chromium",
    "microsoft-edge",
]


def find_browser():
    for candidate in CANDIDATES:
        if candidate and (pathlib.Path(candidate).exists() or shutil.which(candidate)):
            return shutil.which(candidate) or candidate
    sys.exit("No Chromium browser found; set BROWSER to Edge or Chrome's executable.")


def grafana_time(value):
    """Pass Grafana's relative times (now-6h) through; turn a date into epoch ms.

    Grafana reads an ISO date in the URL as UTC, so 07:00 meant 07:00Z and the
    window started hours early. A date with no offset is taken as local time.
    """
    if value.startswith("now") or value.isdigit():
        return value
    try:
        moment = datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        sys.exit(f"Can't read time {value!r}: use now-6h, epoch ms or an ISO date.")
    if moment.tzinfo is None:
        moment = moment.astimezone()
    return str(int(moment.timestamp() * 1000))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("uid", help="dashboard uid")
    parser.add_argument("--panel", type=int, help="show only this panel id")
    parser.add_argument(
        "--from",
        dest="start",
        default="now-24h",
        help="range start: now-6h, epoch ms, or ISO date (local time unless it has an offset)",
    )
    parser.add_argument("--to", dest="end", default="now", help="range end, same forms as --from")
    parser.add_argument("--width", type=int, default=1600)
    parser.add_argument("--height", type=int, default=900)
    parser.add_argument("--crop", type=int, nargs=2, metavar=("TOP", "BOTTOM"))
    parser.add_argument(
        "--var", action="append", default=[], help="dashboard variable, e.g. bulk_api=bulk_api2"
    )
    parser.add_argument("--grafana", default="http://localhost:3000")
    parser.add_argument("--out", type=pathlib.Path, required=True)
    args = parser.parse_args()

    url = f"{args.grafana}/d/{args.uid}?orgId=1&from={grafana_time(args.start)}&to={grafana_time(args.end)}&kiosk&theme=dark"
    if args.panel:
        url += f"&viewPanel=panel-{args.panel}"
    for var in args.var:
        url += f"&var-{var}"

    args.out.parent.mkdir(parents=True, exist_ok=True)
    out = args.out.resolve()
    subprocess.run(
        [
            find_browser(),
            "--headless=new",
            "--disable-gpu",
            "--hide-scrollbars",
            f"--window-size={args.width},{args.height}",
            "--virtual-time-budget=30000",  # let the panels' queries finish
            f"--screenshot={out}",
            url,
        ],
        check=True,
        capture_output=True,
    )
    if args.crop:
        from PIL import Image

        top, bottom = args.crop
        with Image.open(out) as image:
            image.convert("RGB").crop((0, top, image.width, bottom)).save(out)
    print(out)


if __name__ == "__main__":
    main()
