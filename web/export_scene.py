"""Export the desktop Canvas layout for the static browser build."""

import json
from pathlib import Path
from random import Random
import sys
from types import SimpleNamespace
import tkinter as tk

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import app
import traffic_flow
from app import CAR_LANES, SLIP_LANES, IntersectionCanvas
from traffic_data import DIRECTIONS


def export():
    root = tk.Tk()
    root.withdraw()
    try:
        canvas = IntersectionCanvas(root)
        canvas._draw(SimpleNamespace(width=820, height=420))
        labels = {}
        for direction, ids in canvas._items.items():
            for kind, item in zip(("red", "yellow", "green", "countdown"), ids):
                labels[item] = f"{direction}_{kind}"
        shapes = []
        for item in canvas.find_all():
            kind = canvas.type(item)
            values = {key: options[-1] for key, options in canvas.itemconfigure(item).items()}
            tags = canvas.gettags(item)
            dynamic = labels.get(item) or next((tag for tag in tags if tag.startswith("zone_")), "")
            shape = {"kind": kind, "points": canvas.coords(item)}
            if dynamic:
                shape["key"] = dynamic
            if "signal_overlay" in tags:
                shape["overlay"] = True
            for key in ("fill", "outline", "text", "font", "anchor", "arrow", "capstyle", "joinstyle", "dash"):
                if values.get(key) and values[key] != "none":
                    shape[key] = str(values[key])
            if values.get("width"):
                shape["width"] = float(values["width"])
            if values.get("smooth") not in (None, "", "0", "false"):
                shape["smooth"] = True
            shapes.append(shape)
        data = {
            "shapes": shapes,
            "lanes": [CAR_LANES[d] for d in DIRECTIONS],
            "bypasses": [[SLIP_LANES[d][0], DIRECTIONS.index(SLIP_LANES[d][1])] for d in DIRECTIONS],
            "randomState": Random(42).getstate()[1][:-1],
            "road": {name: getattr(traffic_flow, name) for name in (
                "MIN_CAR_SPEED", "MAX_CAR_SPEED", "TURN_SPEED", "ACCELERATION", "BRAKING",
                "FOLLOWING_TIME", "CAR_SPACING", "BYPASS_MERGE_HEADWAY_SECONDS", "INITIAL_QUEUE_SECONDS",
            )},
            "vehicle": {name: getattr(app, name) for name in (
                "CAR_RADIUS", "SLIP_RADIUS", "YIELD_BEFORE_MERGE", "AMBULANCE_LANE", "AMBULANCE_CLEAR_POSITION",
                "TRAFFIC_STEP_SECONDS",
            )},
        }
        (ROOT / "web" / "scene.json").write_text(json.dumps(data, separators=(",", ":")) + "\n", encoding="utf-8")
    finally:
        root.destroy()


if __name__ == "__main__":
    export()
