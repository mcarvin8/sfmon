"""Copy the repo's Grafana dashboards into grafana/dashboards with every row expanded.

The shipped dashboards keep their rows collapsed, so a full-page screenshot
would only show row headers. This writes expanded copies for the local stack
to load; the files under grafana/ at the repo root are not touched.

Grafana only reads provisioned dashboards at startup, so restart it after
running this: docker compose restart grafana
"""

import json
import pathlib

HERE = pathlib.Path(__file__).resolve().parent
SOURCE = HERE.parent.parent / "grafana"
TARGET = HERE / "grafana" / "dashboards"


def expand(dashboard):
    """Move each collapsed row's panels to the top level, stacked below the row."""
    panels, y = [], 0
    for panel in dashboard["panels"]:
        if panel.get("type") == "row":
            children = panel.pop("panels", None) or []
            panel["collapsed"] = False
            panel["panels"] = []
            panel["gridPos"] = {"h": 1, "w": 24, "x": 0, "y": y}
            panels.append(panel)
            y += 1
            if children:
                top = min(child["gridPos"]["y"] for child in children)
                for child in children:
                    child["gridPos"]["y"] += y - top
                    panels.append(child)
                y = max(child["gridPos"]["y"] + child["gridPos"]["h"] for child in children)
        else:
            grid = panel["gridPos"]
            grid["y"] = max(grid["y"], y)
            panels.append(panel)
            y = max(y, grid["y"] + grid["h"])
    dashboard["panels"] = panels
    return dashboard


def main():
    TARGET.mkdir(parents=True, exist_ok=True)
    for path in sorted(SOURCE.glob("*.json")):
        dashboard = expand(json.loads(path.read_text(encoding="utf-8")))
        (TARGET / path.name).write_text(json.dumps(dashboard), encoding="utf-8")
        print(f"{path.name}: {len(dashboard['panels'])} panels, uid {dashboard['uid']}")


if __name__ == "__main__":
    main()
