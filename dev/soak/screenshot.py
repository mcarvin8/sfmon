"""Screenshot a Grafana dashboard or one panel from the local soak stack.

Uses a Chromium browser (Edge or Chrome) in headless mode against Grafana's
kiosk view, then optionally crops the result with Pillow (pip install pillow).

Examples:
    # whole Production Monitoring dashboard over the last 24 hours
    python screenshot.py edqq6je4aevb4b --height 6000 --out shots/monitoring.png

    # one panel, by its id in the dashboard JSON
    python screenshot.py salesforce-auditing --panel 89 --from now-24h --out shots/success-rate.png

    # a band of a full-page capture (top, bottom in pixels)
    python screenshot.py feya5pwtlxxc0d --height 1400 --crop 130 1230 --out shots/health-check.png

Dashboard uids: edqq6je4aevb4b (Production Monitoring), salesforce-auditing
(Auditing), feya5pwtlxxc0d (Tech Debt). Headless Chromium won't render a
window narrower than about 500px, so check phone layouts some other way.
"""

import argparse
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


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("uid", help="dashboard uid")
    parser.add_argument("--panel", type=int, help="show only this panel id")
    parser.add_argument("--from", dest="start", default="now-24h", help="Grafana time range start")
    parser.add_argument("--to", dest="end", default="now", help="Grafana time range end")
    parser.add_argument("--width", type=int, default=1600)
    parser.add_argument("--height", type=int, default=900)
    parser.add_argument("--crop", type=int, nargs=2, metavar=("TOP", "BOTTOM"))
    parser.add_argument(
        "--var", action="append", default=[], help="dashboard variable, e.g. bulk_api=bulk_api2"
    )
    parser.add_argument("--grafana", default="http://localhost:3000")
    parser.add_argument("--out", type=pathlib.Path, required=True)
    args = parser.parse_args()

    url = f"{args.grafana}/d/{args.uid}?orgId=1&from={args.start}&to={args.end}&kiosk&theme=dark"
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
