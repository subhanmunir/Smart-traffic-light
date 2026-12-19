"""Tkinter desktop demo for the adaptive four-way signal controller."""

import csv
from copy import deepcopy
import re
import tkinter as tk
from datetime import date, datetime, time
from math import cos, hypot, pi, sin
from pathlib import Path
from random import Random
from time import monotonic
from tkinter import messagebox, ttk

from ambulance_tracker import CLEARANCE_DISTANCE_METRES, DETECTION_RADII
from controller import AMBULANCE_LANE_ENTRY_METRES, IntersectionState, TrafficController
from traffic_data import DEFAULT_CSV, DESTINATIONS, TrafficHistory, destination_totals, zone_name
from traffic_flow import CAR_SPACING, MAX_CAR_SPEED, MIN_CAR_SPEED, NO_TRIPS, ApproachTraffic, Bypass, Car


BACKGROUND = "#0c1324"
PANEL = "#19243c"
BORDER = "#435675"
BLUE = "#b6abff"
TEXT = "#eff4ff"
MUTED = "#b2c2dc"
GREEN = "#5df0aa"
RED = "#ff777d"
YELLOW = "#ffd05c"
SIGNAL_COLOURS = {"red": RED, "yellow": YELLOW, "green": GREEN}
DESTINATION_COLOURS = {"north": "#ffda8b", "east": "#8bd9ff", "south": "#c4b4ff", "west": "#99e7bc"}
DESTINATION_ARROWS = {"north": "↑", "east": "→", "south": "↓", "west": "←"}
FONT = "Segoe UI Variable Display"
CAR_RADIUS = 6.5
FRAME_MS = 16
AMBULANCE_REPLAY_SPEED = 12
CLEARANCE_REPLAY_SPEED = 2
TRAFFIC_STEP_SECONDS = 1 / 30
# Stop-line position, travel direction, and upstream distance at the base map size.
CAR_LANES = {
    "north": tuple((x, 125, 0, 1, 125) for x in (425, 455, 485)),
    "east": tuple((532, y, -1, 0, 288) for y in (224, 252)),
    "south": tuple((x, 295, 0, -1, 125) for x in (335, 365, 395)),
    "west": tuple((288, y, 1, 0, 288) for y in (168, 196)),
}
# Curb lane index and the approach whose through traffic the bypass joins.
SLIP_LANES = {
    "north": (2, "west"),
    "east": (1, "north"),
    "south": (0, "east"),
    "west": (0, "south"),
}
SLIP_RADIUS = 124
SLIP_ARC_LENGTH = SLIP_RADIUS * pi / 2
YIELD_BEFORE_MERGE = 30
AMBULANCE_LANE = 1
AMBULANCE_CLEAR_POSITION = 190  # Rear of the icon is beyond the far stop line.


def rounded(canvas, x, y, right, bottom, radius, **style):
    return canvas.create_polygon(
        x + radius, y, right - radius, y, right, y, right, y + radius,
        right, bottom - radius, right, bottom, right - radius, bottom,
        x + radius, bottom, x, bottom, x, bottom - radius, x, y + radius, x, y,
        smooth=True, splinesteps=16, outline='', **style,
    )


def button_surface(root, colour):
    """Transparent rounded corners for stretchable ttk button backgrounds."""
    image = tk.PhotoImage(master=root, width=29, height=29)
    for y in range(29):
        inset = round(14 - (196 - (y - 14) ** 2) ** 0.5)
        image.put(colour, to=(inset, y, 29 - inset, y + 1))
    return image


def car_coordinates(path, distance: float, turns: bool) -> tuple[float, float]:
    """Draw through traffic and optional right turns from the centre-line lanes."""
    x, y, dx, dy, _ = path
    lateral = abs(y - 210) if dx else abs(x - 410)
    if not turns or lateral > 30:
        return x + dx * distance, y + dy * distance

    to_centre = abs(x - 410) if dx else abs(y - 210)
    inner_lane = 15 if dx else 14
    radius = 78
    return turn_coordinates(path, distance, to_centre + inner_lane - radius, radius, side=-1)


def turn_coordinates(path, distance: float, bend_start: float, radius: float,
                     side: int) -> tuple[float, float]:
    """Follow a straight lane, a quarter circle, then the receiving lane."""
    x, y, dx, dy, _ = path
    if distance <= bend_start:
        return x + dx * distance, y + dy * distance

    travel = distance - bend_start
    angle = min(travel / radius, pi / 2)
    forward = bend_start + radius * sin(angle)
    sideways = radius * (1 - cos(angle)) + max(0, travel - radius * pi / 2)
    return x + dx * forward + side * dy * sideways, y + dy * forward - side * dx * sideways


def slip_start(path) -> float:
    x, y, dx, _, _ = path
    to_centre = abs(x - 410) if dx else abs(y - 210)
    receiving_lane_offset = 75 if dx else 42
    return to_centre - receiving_lane_offset - SLIP_RADIUS


def slip_coordinates(path, distance: float) -> tuple[float, float]:
    return turn_coordinates(path, distance, slip_start(path), SLIP_RADIUS, side=1)


class IntersectionCanvas(tk.Canvas):
    """Draw a plan view of the crossing and display the controller's signals."""

    def __init__(self, parent: tk.Misc) -> None:
        super().__init__(parent, background="#183344", highlightthickness=0, width=820, height=420)
        self._state: IntersectionState | None = None
        self._items: dict[str, tuple[int, int, int, int]] = {}
        self._car_items: list[tuple[int, str]] = []
        self._ambulance_items: tuple[int, int] | None = None
        self.ambulance_car: Car | None = None
        self._traffic = {direction: ApproachTraffic(len(lanes), SLIP_LANES[direction][0])
                         for direction, lanes in CAR_LANES.items()}
        self._scale = 1.0
        self._extra_x = self._extra_y = 0.0
        self.bind("<Configure>", self._draw)

    def _draw(self, event: tk.Event) -> None:
        self.delete("all")
        self._items.clear()
        self._car_items.clear()
        self._ambulance_items = None
        scale = min(event.width / 820, event.height / 420)
        extra_x = (event.width / scale - 820) / 2
        extra_y = (event.height / scale - 420) / 2
        self._scale, self._extra_x, self._extra_y = scale, extra_x, extra_y
        road = "#293751"
        curb = "#58748c"
        marking = "#8798ae"
        self.create_rectangle(-extra_x, 142, 820 + extra_x, 278, fill="#2c5062", outline="")
        self.create_rectangle(308, -extra_y, 512, 420 + extra_y, fill="#2c5062", outline="")
        self.create_rectangle(-extra_x, 150, 820 + extra_x, 270, fill=curb, outline="")
        self.create_rectangle(316, -extra_y, 504, 420 + extra_y, fill=curb, outline="")
        self.create_rectangle(-extra_x, 154, 820 + extra_x, 266, fill=road, outline="")
        self.create_rectangle(320, -extra_y, 500, 420 + extra_y, fill=road, outline="")

        self._draw_slip_lanes(scale, road)

        centre_line = "#b29e79"
        for start, end in ((-extra_x, 297), (523, 820 + extra_x)):
            self.create_line(start, 210, end, 210, fill=centre_line, width=2)
            for y in (182, 238):
                self.create_line(start, y, end, y, fill=marking, dash=(8, 8))
        for start, end in ((-extra_y, 132), (288, 420 + extra_y)):
            self.create_rectangle(404, start, 416, end, fill="#435a5a", outline="")
            for x in (403, 417):
                self.create_line(x, start, x, end, fill=centre_line, width=2)
            for x in (350, 380, 440, 470):
                self.create_line(x, start, x, end, fill=marking, dash=(8, 8))

        for y in range(168, 252, 12):
            for x in (300, 509):
                self.create_rectangle(x, y, x + 11, y + 7, fill=marking, outline="")
        for x in range(338, 487, 14):
            for y in (136, 273):
                self.create_rectangle(x, y, x + 7, y + 11, fill=marking, outline="")

        self._draw_zones(scale)

        self._draw_lane_arrows(marking)
        self._draw_signals(scale)

        self.scale("all", 0, 0, scale, scale)
        self.move("all", (event.width - 820 * scale) / 2, (event.height - 420 * scale) / 2)
        # Mask the outer corners after scaling so their radius stays constant.
        for x, sx in ((0, 1), (event.width, -1)):
            for y, sy in ((0, 1), (event.height, -1)):
                points = [x, y]
                for i in range(17):
                    angle = i * pi / 32
                    points.extend((x + sx * 20 * (1 - cos(angle)),
                                   y + sy * 20 * (1 - sin(angle))))
                self.create_polygon(points, fill=BACKGROUND, outline="")
        self._paint_signals()
        self._paint_destinations()
        self.paint_cars()

    def _draw_slip_lanes(self, scale: float, road: str) -> None:
        for direction, (index, _) in SLIP_LANES.items():
            path = CAR_LANES[direction][index]
            start = slip_start(path)
            _, _, dx, dy, _ = path
            edges = ([], [])
            for step in range(41):
                fraction = step / 40
                angle = fraction * pi / 2
                x, y = slip_coordinates(path, start + fraction * SLIP_ARC_LENGTH)
                nx = dy * cos(angle) - dx * sin(angle)
                ny = -dx * cos(angle) - dy * sin(angle)
                for edge, offset in zip(edges, (-10, 10)):
                    edge.append((x + nx * offset, y + ny * offset))
            self.create_polygon(*(edges[0] + edges[1][::-1]), fill=road, outline="")
            # Continue the curb through the blue corner and leave the joins open.
            outside = [(x, y) for x, y in edges[1] if (x < 320 or x > 500) and (y < 154 or y > 266)]
            self.create_line(*outside, fill="#6c929e", width=max(1, 1.5 * scale),
                             capstyle="round", joinstyle="round")

        island = ((284, 157), (302, 149), (315, 133), (324, 116),
                  (325, 142), (322, 151), (311, 157))
        for sx in (-1, 1):
            for sy in (-1, 1):
                points = [(410 + sx * (x - 410), 210 + sy * (y - 210)) for x, y in island]
                self.create_polygon(*points, smooth=True, splinesteps=16, fill="#254d5e",
                                    outline="#7299a5", width=max(1, 1.5 * scale), tags="corner_island")

    def _draw_lane_arrows(self, marking: str) -> None:
        for direction, lanes in CAR_LANES.items():
            slip_index, _ = SLIP_LANES[direction]
            for index, path in enumerate(lanes):
                x, y, dx, dy, _ = path
                if index == slip_index:
                    start = slip_start(path)
                    arrow = [
                        coordinate
                        for distance in range(42, 81, 4)
                        for coordinate in slip_coordinates(path, start + distance)
                    ]
                    self.create_line(*arrow, fill="#c1d7dc", width=max(1, 1.8 * self._scale),
                                     arrow="last", arrowshape=(7, 9, 5))
                    marking_distance = SLIP_ARC_LENGTH - YIELD_BEFORE_MERGE + 8
                    yield_x, yield_y = slip_coordinates(path, start + marking_distance)
                    angle = marking_distance / SLIP_RADIUS
                    tx = dx * cos(angle) + dy * sin(angle)
                    ty = dy * cos(angle) - dx * sin(angle)
                    for lateral in (-5.5, 0, 5.5):
                        px, py = yield_x - lateral * ty, yield_y + lateral * tx
                        self.create_polygon(
                            px - 5 * tx, py - 5 * ty,
                            px + 3 * tx - 2 * ty, py + 3 * ty + 2 * tx,
                            px + 3 * tx + 2 * ty, py + 3 * ty - 2 * tx,
                            fill="#d6e6ee", outline="", tags="yield_marking",
                        )
                self.create_line(x - 40 * dx, y - 40 * dy, x - 20 * dx, y - 20 * dy,
                                 fill=marking, arrow="last", arrowshape=(5, 8, 4))
                if index == (0 if direction in ("north", "east") else len(lanes) - 1):
                    self.create_line(
                        x - 34 * dx, y - 34 * dy, x - 27 * dx - 7 * dy, y - 27 * dy + 7 * dx,
                        fill=marking, arrow="last", arrowshape=(4, 5, 3),
                    )

    def _draw_signals(self, scale: float) -> None:
        label_font = (FONT, -round(max(8, 10 * scale)), "bold")
        timer_font = ("Consolas", -round(max(11, 16 * scale)), "bold")
        # The stop bars stay on the approach. The heads face that approach
        # from overhead masts across the intersection.
        for direction, arrow, head, pole, readout, stop_bar in (
            ("north", "↓", (470, 312), (410, 312), (434, 312), (418, 133, 497, 133)),
            ("east", "←", (269, 238), (269, 282), (233, 231), (524, 211, 524, 263)),
            ("south", "↑", (380, 108), (410, 108), (416, 108), (323, 287, 402, 287)),
            ("west", "→", (550, 182), (550, 135), (586, 189), (296, 157, 296, 209)),
        ):
            self.create_line(*stop_bar, fill="#edf3ff", width=max(2, 3 * scale))
            x, y = head
            pole_x, pole_y = pole
            tags = ("signal_overlay", f"signal_{direction}")
            self.create_line(*pole, *head, fill="#8198ab", width=max(1, 2 * scale),
                             capstyle="round", tags=tags)
            self.create_oval(pole_x - 4, pole_y - 4, pole_x + 4, pole_y + 4,
                             fill="#9db4c1", outline="#263d4e", tags=tags)
            rounded(self, x - 9, y - 19, x + 9, y + 19, 6, fill="#090f1b", tags=tags)
            lamps = tuple(
                self.create_oval(x - 3.5, lamp_y - 3.5, x + 3.5, lamp_y + 3.5, outline="", tags=tags)
                for lamp_y in (y - 10, y, y + 10)
            )
            label_x, label_y = readout
            rounded(self, label_x - 26, label_y - 16, label_x + 26, label_y + 16, 7,
                    fill="#0e2232", tags=tags)
            self.create_text(label_x, label_y - 7, text=f"{direction.title()} {arrow}",
                             fill=TEXT, font=label_font, tags=tags)
            digits = self.create_text(label_x, label_y + 6, font=timer_font, tags=tags)
            self._items[direction] = (*lamps, digits)

    def _draw_zones(self, scale: float) -> None:
        label_font = (FONT, -round(max(9, 14 * scale)), "bold")
        detail_font = (FONT, -round(max(8, 11 * scale)))
        self.create_text(20, 25, anchor="w", text="Car color shows destination", fill=TEXT, font=detail_font)
        self.create_text(20, 42, anchor="w", text="Zone counts in cars/min", fill=MUTED, font=detail_font)

        # School grounds beside the north approach, with a walk to the crossing.
        self.create_line(292, 103, 292, 122, 287, 125, fill="#bbad76", width=5)
        for step in range(4):
            x, y = 288 + step * 5, 125 + step * 5
            self.create_line(x - 3, y + 3, x + 3, y - 3, fill="#c4ccd6", width=max(1, 2 * scale))
        rounded(self, 185, 15, 303, 119, 12, fill="#304e49",
                width=max(1, 1.5 * scale), tags="zone_north")
        self.create_rectangle(202, 63, 274, 98, fill="#d4ad70", outline="")
        self.create_polygon(196, 64, 238, 46, 280, 64, fill="#b0774f", outline="")
        self.create_rectangle(231, 76, 245, 98, fill="#53463f", outline="")
        for x in (210, 254):
            self.create_rectangle(x, 74, x + 12, 84, fill="#597383", outline="")
        self.create_line(238, 101, 292, 101, 292, 119, fill="#bbad76", width=4)

        # Offices and shops share the east district.
        self.create_rectangle(737, 106, 754, 150, fill="#506278", outline="")
        rounded(self, 673, 15, 808, 141, 12, fill="#30465a",
                width=max(1, 1.5 * scale), tags="zone_east")
        self.create_rectangle(688, 46, 721, 115, fill="#617897", outline="")
        self.create_rectangle(686, 45, 723, 50, fill="#a5bbce", outline="")
        for y in (56, 67, 78, 89):
            for x in (694, 706):
                self.create_rectangle(x, y, x + 9, y + 6, fill="#add5dc", outline="")
        self.create_rectangle(700, 102, 710, 115, fill="#405671", outline="")
        self.create_rectangle(730, 58, 791, 92, fill="#8d7597", outline="")
        for x in (733, 763):
            self.create_rectangle(x, 66, x + 24, 86, fill="#c4c4d9", outline="")
            self.create_rectangle(x, 62, x + 24, 69, fill="#cc8b83", outline="")
        self.create_rectangle(730, 96, 791, 119, fill="#46566a", outline="")
        for x in (738, 750, 776, 788):
            self.create_line(x, 100, x, 114, fill="#94a7b9")

        # Homes face the local road feeding the west approach.
        self.create_rectangle(71, 270, 83, 328, fill="#506278", outline="")
        rounded(self, 15, 300, 149, 407, 12, fill="#2f5049",
                width=max(1, 1.5 * scale), tags="zone_west")
        self.create_line(77, 300, 77, 328, 124, 328, fill="#819081", width=4)
        for x, y in ((28, 352), (64, 363), (108, 352)):
            self.create_rectangle(x, y - 8, x + 23, y + 11, fill="#d2bd9c", outline="")
            self.create_polygon(x - 3, y - 6, x + 11, y - 18, x + 26, y - 6,
                                fill="#a76c68", outline="")
            self.create_rectangle(x + 9, y + 2, x + 15, y + 11, fill="#696177", outline="")

        # The divided north–south road carries through traffic from the south.
        self.create_line(509, 372, 533, 372, fill="#7795ad", width=3)
        rounded(self, 520, 350, 650, 394, 8, fill="#30445b",
                width=max(1, 1.5 * scale), tags="zone_south")

        for direction, x, title_y, readings_y in (
            ("north", 244, 32, 109), ("east", 740, 32, 129),
            ("south", 585, 363, 382), ("west", 82, 382, 398),
        ):
            self.create_text(x, title_y, text=f"{DESTINATION_ARROWS[direction]} {zone_name(direction, '')}",
                             fill=DESTINATION_COLOURS[direction], font=label_font, tags=f"zone_title_{direction}")
            self.create_text(x - 5 if direction == "north" else x, readings_y,
                             fill=TEXT, font=detail_font, tags=f"zone_counts_{direction}")

    def reset_traffic(self, state: IntersectionState) -> None:
        self.ambulance_car = None
        rng = Random(42)  # Keep the same scenario repeatable for the classroom demo.
        self._traffic = {
            direction: ApproachTraffic(len(lanes), SLIP_LANES[direction][0],
                                       state.routes.get(direction, NO_TRIPS), rng=rng)
            for direction, lanes in CAR_LANES.items()
        }
        self.paint_cars()

    def advance_traffic(self, seconds: float, state: IntersectionState) -> None:
        # Fast playback can cover several normal updates in one paint. Keep
        # the lane and merge checks at their usual simulation time step.
        while seconds > 0:
            step = min(seconds, TRAFFIC_STEP_SECONDS)
            self._advance_traffic_step(step, state)
            seconds -= step

    def _advance_traffic_step(self, seconds: float, state: IntersectionState) -> None:
        if (self.ambulance_car is None and state.ambulance_stage == "priority"
                and state.ambulance_distance <= AMBULANCE_LANE_ENTRY_METRES + 1e-8):
            lane = self._traffic["north"].lanes[AMBULANCE_LANE]
            entrance = -CAR_LANES["north"][AMBULANCE_LANE][4] - self._extra_y
            position = min(entrance, lane.cars[-1].position - CAR_SPACING) if lane.cars else entrance
            lane.add_car(position, "through")
            self.ambulance_car = lane.cars[-1]
        hold_merges = state.ambulance_stage not in ("", "approaching")
        bypasses = {direction: self._bypass_control(direction, seconds, hold_merges)
                    for direction in SLIP_LANES}

        for direction, lanes in CAR_LANES.items():
            # Lanes on the same approach have the same length.
            _, _, dx, _, upstream = lanes[0]
            extension = self._extra_x if dx else self._extra_y
            # Allow a turn onto the longer road to finish beyond the canvas edge.
            exit_distance = max(410 + self._extra_x, 210 + self._extra_y) + 220
            signal = state.signals[direction]
            self._traffic[direction].advance(
                seconds, state.routes.get(direction, NO_TRIPS), signal.colour == "green",
                -upstream - extension - CAR_RADIUS, exit_distance, bypasses[direction],
            )

    def _bypass_control(self, direction: str, seconds: float, hold_merges: bool) -> Bypass:
        index, through_direction = SLIP_LANES[direction]
        path = CAR_LANES[direction][index]
        start = slip_start(path)
        merge = start + SLIP_ARC_LENGTH
        merge_x, merge_y = slip_coordinates(path, merge)
        through_index = SLIP_LANES[through_direction][0]
        x, y, dx, dy, _ = CAR_LANES[through_direction][through_index]
        merge_position = (merge_x - x) * dx + (merge_y - y) * dy
        remaining = (
            410 + self._extra_x - (merge_x - 410) * dx
            if dx else 210 + self._extra_y - (merge_y - 210) * dy
        )
        # Leave room for the turn and for speed differences on the shared exit.
        gap_ahead = CAR_SPACING + (MAX_CAR_SPEED - MIN_CAR_SPEED) * remaining / MIN_CAR_SPEED
        gap_behind = gap_ahead + MAX_CAR_SPEED * (seconds + YIELD_BEFORE_MERGE / MIN_CAR_SPEED)
        clear = not hold_merges and all(
            not -gap_behind < car.position - merge_position < gap_ahead
            for car in self._traffic[through_direction].lanes[through_index].cars if car.movement == "through"
        )
        return Bypass(start + 45, merge - YIELD_BEFORE_MERGE, clear)

    def paint_cars(self) -> None:
        half_length = 7 * self._scale
        half_width = 4 * self._scale
        item_index = 0
        for direction, paths in CAR_LANES.items():
            for path, lane in zip(paths, self._traffic[direction].lanes):
                for car in lane.cars:
                    if car is self.ambulance_car:
                        continue
                    if car.movement == "left":
                        road_x, road_y = slip_coordinates(path, car.position)
                        ahead_x, ahead_y = slip_coordinates(path, car.position + 1)
                    else:
                        road_x, road_y = car_coordinates(path, car.position, car.movement == "right")
                        ahead_x, ahead_y = car_coordinates(path, car.position + 1, car.movement == "right")
                    x = (road_x + self._extra_x) * self._scale
                    y = (road_y + self._extra_y) * self._scale
                    colour = DESTINATION_COLOURS[DESTINATIONS[direction][car.movement]]
                    dx, dy = ahead_x - road_x, ahead_y - road_y
                    length = hypot(dx, dy)
                    dx, dy = dx / length, dy / length
                    bounds = tuple(coordinate for along, across in (
                        (half_length, half_width), (half_length, -half_width),
                        (-half_length, -half_width), (-half_length, half_width),
                    ) for coordinate in (x + along * dx - across * dy, y + along * dy + across * dx))
                    if item_index < len(self._car_items):
                        item, previous_colour = self._car_items[item_index]
                        self.coords(item, *bounds)
                        if colour != previous_colour:
                            self.itemconfigure(item, fill=colour)
                            self._car_items[item_index] = (item, colour)
                    else:
                        item = self.create_polygon(*bounds, fill=colour, outline="#142b3b", tags="car")
                        self._car_items.append((item, colour))
                    item_index += 1
        for item, _ in self._car_items[item_index:]:
            self.delete(item)
        del self._car_items[item_index:]
        self.tag_raise("signal_overlay")
        self._paint_ambulance()

    def _paint_ambulance(self) -> None:
        car = self.ambulance_car
        if (car is None or not any(vehicle is car for vehicle in self._traffic["north"].lanes[AMBULANCE_LANE].cars)):
            if self._ambulance_items is not None:
                self.delete("ambulance")
                self._ambulance_items = None
            return
        road_x, road_y = car_coordinates(CAR_LANES["north"][AMBULANCE_LANE], car.position, False)
        x = (road_x + self._extra_x) * self._scale
        y = (road_y + self._extra_y) * self._scale
        half_width = 5 * self._scale
        half_height = 9 * self._scale
        bounds = (x - half_width, y - half_height, x + half_width, y + half_height)
        if self._ambulance_items is None:
            body = self.create_rectangle(*bounds, fill="#f8fafc", outline="#a52b43", width=2, tags="ambulance")
            cross = self.create_text(x, y, text="+", fill="#a52b43",
                                     font=(FONT, max(9, round(15 * self._scale)), "bold"), tags="ambulance")
            self._ambulance_items = (body, cross)
        else:
            body, cross = self._ambulance_items
            self.coords(body, *bounds)
            self.coords(cross, x, y)
        self.tag_raise("ambulance")

    def show_state(self, state: IntersectionState) -> None:
        self._state = state
        self._paint_signals()
        self._paint_destinations()

    def _paint_destinations(self) -> None:
        if self._state is None:
            return
        totals = destination_totals(self._state.routes)
        busiest = max(totals.values())
        for direction, to_zone in totals.items():
            from_zone = self._state.signals[direction].expected_arrivals
            label = zone_name(direction, self._state.traffic_context)
            self.itemconfigure(f"zone_title_{direction}", text=f"{DESTINATION_ARROWS[direction]} {label}")
            self.itemconfigure(f"zone_counts_{direction}", text=f"To {to_zone:.1f}  ·  From {from_zone:.1f}")
            outline = DESTINATION_COLOURS[direction] if to_zone == busiest and busiest > 0 else ""
            self.itemconfigure(f"zone_{direction}", outline=outline)

    def _paint_signals(self) -> None:
        for direction, (red, yellow, green, digits) in self._items.items():
            signal = self._state.signals[direction] if self._state else None
            colour = signal.colour if signal else None
            self.itemconfigure(red, fill=RED if colour == "red" else "#543238")
            self.itemconfigure(yellow, fill=YELLOW if colour == "yellow" else "#594c2f")
            self.itemconfigure(green, fill=GREEN if colour == "green" else "#264a3d")
            self.itemconfigure(digits, text=str(signal.countdown) if signal and signal.countdown is not None else "",
                               fill=SIGNAL_COLOURS.get(colour, MUTED))


class TrafficSimulator(ttk.Frame):
    def __init__(self, root: tk.Tk, csv_path: Path = DEFAULT_CSV) -> None:
        self._history = TrafficHistory(csv_path)
        with csv_path.open(encoding="utf-8", newline="") as csv_file:
            dates = sorted({date.fromisoformat(row["date"]) for row in csv.DictReader(csv_file)})
        if not dates:
            raise ValueError("The traffic data file has no dates.")
        self._dates = {day.strftime("%A, %d %B %Y"): day for day in dates}
        self._controller: TrafficController | None = None
        self._start_settings: tuple[str, str] | None = None
        self._timer: str | None = None
        self._last_frame = self._second_progress = 0.0

        root.title("Traffic Signal Simulator")
        root.configure(background=BACKGROUND)
        root.geometry("1080x690")
        root.minsize(720, 640)

        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure("Simulator.TFrame", background=BACKGROUND)
        self._surfaces = []
        for name, normal, hover, foreground in (
            ("Start.TButton", BLUE, "#d1caff", BACKGROUND),
            ("Running.Start.TButton", "#85d5ff", "#ade3ff", BACKGROUND),
            ("Action.TButton", "#303457", "#434674", BLUE),
        ):
            faces = [button_surface(root, colour) for colour in (normal, hover, "#25324b")]
            self._surfaces.extend(faces)
            element = name + ".surface"
            style.element_create(element, "image", faces[0], ("disabled", faces[2]),
                                 ("active", faces[1]), border=14, padding=(10, 9), sticky="nsew")
            style.layout(name, [(element, {"sticky": "nsew", "children": [
                ("Button.focus", {"children": [("Button.label", {"sticky": "nsew"})]})
            ]})])
            style.configure(name, foreground=foreground, background=PANEL if name == "Action.TButton" else BACKGROUND,
                            font=(FONT, 10, "bold"), anchor="center")
            style.map(name, foreground=[("disabled", MUTED)], background=[("disabled", PANEL), ("active", PANEL)])
        for widget_style in ("TEntry", "TCombobox"):
            style.configure(widget_style, padding=(8, 6), foreground=TEXT, fieldbackground=BACKGROUND,
                            background=PANEL, bordercolor=BORDER, lightcolor=BACKGROUND, darkcolor=BACKGROUND,
                            insertcolor=TEXT, arrowcolor=TEXT)
            style.map(widget_style, fieldbackground=[("readonly", BACKGROUND)],
                      foreground=[("readonly", TEXT)], bordercolor=[("focus", BLUE)])
        root.option_add("*TCombobox*Listbox.background", BACKGROUND)
        root.option_add("*TCombobox*Listbox.foreground", TEXT)
        root.option_add("*TCombobox*Listbox.selectBackground", "#434674")
        root.option_add("*TCombobox*Listbox.selectForeground", TEXT)
        super().__init__(root, style="Simulator.TFrame", padding=(20, 16))
        self.pack(fill="both", expand=True)

        header = tk.Frame(self, background=BACKGROUND)
        header.pack(fill="x")
        self._clock = tk.StringVar(self, "--:--:--")
        self._traffic_pattern = tk.StringVar(self, "Traffic simulator")
        self._reason = tk.StringVar(self, "Choose a date and time, then press Start.")
        icon = tk.Canvas(header, width=42, height=42, bg=BACKGROUND, highlightthickness=0)
        icon.pack(side="left", padx=(0, 10))
        rounded(icon, 0, 0, 42, 42, 14, fill=BLUE)
        for x, height in ((11, 10), (21, 24), (31, 16)):
            icon.create_line(x, 21-height/2, x, 21+height/2, width=4, capstyle="round", fill=BACKGROUND)
        self._headline = tk.Label(header, textvariable=self._traffic_pattern, bg=BACKGROUND,
                                  fg=TEXT, font=(FONT, 20, "bold"), anchor="w")
        self._headline.pack(side="left")
        self._clock_label = tk.Label(header, textvariable=self._clock, bg=BACKGROUND,
                                     fg=BLUE, font=("Consolas", 13, "bold"))
        self._clock_label.pack(side="right")
        self._reason_label = tk.Label(self, textvariable=self._reason, bg=BACKGROUND, fg=MUTED,
                                      font=(FONT, 12), justify="left", anchor="w")
        self._reason_label.pack(fill="x", pady=(5, 14))
        self._reason_label.bind("<Configure>",
                                lambda event: self._reason_label.configure(wraplength=max(1, event.width - 6)))

        self._setup = tk.Frame(self, bg=BACKGROUND)
        self._setup.pack(side="bottom", fill="x", pady=(12, 0))
        controls = tk.Frame(self._setup, bg=BACKGROUND)
        controls.pack(fill="x")
        controls.columnconfigure(1, weight=1)
        self._date = tk.StringVar(self, next(iter(self._dates)))
        self._time = tk.StringVar(self, "07:45")
        for column, title in ((0, "Date"), (2, "HH:MM")):
            tk.Label(controls, text=title, bg=BACKGROUND, fg=MUTED, font=(FONT, 10)).grid(
                row=0, column=column, padx=(0, 6))
        self.date_dropdown = ttk.Combobox(controls, textvariable=self._date, values=tuple(self._dates),
                                          state="readonly", font=(FONT, 10), width=26)
        self.date_dropdown.grid(row=0, column=1, sticky="ew", padx=(0, 12))
        self.time_entry = ttk.Entry(controls, textvariable=self._time, font=("Consolas", 11), width=6)
        self.time_entry.grid(row=0, column=3, padx=(0, 10))
        self.time_entry.bind("<Return>", self.start)
        self.start_button = ttk.Button(controls, text="Start", style="Start.TButton", width=8, command=self.start)
        self.start_button.grid(row=0, column=4)
        self._error = tk.StringVar(self)
        self._feedback = tk.Label(self._setup, textvariable=self._error, bg=BACKGROUND, fg=TEXT)

        map_panel = tk.Frame(self, background=BACKGROUND)
        map_panel.pack(fill="both", expand=True)
        sidebar = tk.Frame(map_panel, background=PANEL, padx=12, pady=12)
        sidebar.pack(side="right", fill="y", padx=(12, 0))
        self._presenting = False
        self._present = ttk.Button(sidebar, text="Present  F11", style="Action.TButton",
                                   command=self._toggle_presentation)
        self._present.pack(side="bottom", fill="x", pady=(10, 0))
        root.bind("<F11>", self._toggle_presentation)
        root.bind("<Escape>", lambda event: self._presenting and self._toggle_presentation())
        self._progress = tk.StringVar(self, "—")
        self.next_cycle_button = ttk.Button(sidebar, text="+ Next cycle", style="Action.TButton", state="disabled",
                                            command=self._next_cycle)
        self.next_cycle_button.pack(side="bottom", fill="x")
        self.ambulance_button = ttk.Button(sidebar, text="Ambulance demo", style="Action.TButton",
                                            command=self._start_ambulance)
        self.ambulance_button.pack(side="bottom", fill="x", pady=(4, 0))
        self._radius = tk.StringVar(self, "500 m")
        self.radius_dropdown = ttk.Combobox(sidebar, textvariable=self._radius, state="readonly", width=9,
                                           values=tuple(f"{radius} m" for radius in DETECTION_RADII))
        self.radius_dropdown.pack(side="bottom", fill="x")
        tk.Label(sidebar, text="Detection radius", bg=PANEL, fg=MUTED, font=(FONT, 9)).pack(side="bottom")
        tk.Label(sidebar, text="Cycle", bg=PANEL, fg=TEXT, font=(FONT, 15, "bold")).pack(anchor="w")
        self._cycle_start = tk.StringVar(self)
        tk.Label(sidebar, textvariable=self._cycle_start, bg=PANEL, fg=TEXT, font=(FONT, 10)).pack(anchor="w")
        tk.Label(sidebar, textvariable=self._progress, bg=PANEL, fg=MUTED, font=(FONT, 11)).pack(anchor="w")
        self.slider = tk.Canvas(sidebar, width=128, height=1, bg=PANEL, highlightthickness=0,
                                takefocus=True, cursor="hand2")
        self.slider.pack(fill="both", expand=True, pady=12)
        self._green_starts = {}
        self.slider.bind("<Configure>", self._draw_markers)
        self.slider.bind("<B1-Motion>", self._scrub)
        self.slider.bind("<Up>", lambda event: self._step_slider(1))
        self.slider.bind("<Down>", lambda event: self._step_slider(-1))
        self._dragging = False
        self.slider.bind("<ButtonPress-1>", self._begin_drag)
        self.slider.bind("<ButtonRelease-1>", self._end_drag)
        self.canvas = IntersectionCanvas(map_panel)
        self.canvas.pack(fill="both", expand=True)
        root.protocol("WM_DELETE_WINDOW", self._close)
        self._date.trace_add("write", self._settings_changed)
        self._time.trace_add("write", self._settings_changed)
        self._settings_changed()

    def _settings_changed(self, *_) -> None:
        selected_date, time_text = self._date.get(), self._time.get().strip()
        if self._error.get():
            self._feedback.pack_forget()
            self._error.set("")
        if self._start_settings is not None:
            if (selected_date, time_text) == self._start_settings:
                self.start_button.configure(text="Running", style="Running.Start.TButton", state="disabled")
            else:
                self.start_button.configure(text="Reset", style="Start.TButton", state="normal")
            return
        if not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", time_text):
            return
        when = datetime.combine(self._dates[selected_date], time.fromisoformat(time_text))
        state = TrafficController(when, self._history).snapshot()
        self.canvas.reset_traffic(state)
        self._begin_cycle(state)
        self.next_cycle_button.configure(state="disabled")
        self._display(state)

    def _toggle_presentation(self, event=None) -> None:
        if self._controller is None:
            self.start()
            if self._controller is None:
                return
        self._presenting = not self._presenting
        root = self.winfo_toplevel()
        root.attributes("-fullscreen", self._presenting)
        if self._presenting:
            self._setup.pack_forget()
            self.canvas.focus_set()
        else:
            self._setup.pack(side="bottom", fill="x", pady=(12, 0), before=self.canvas.master)
        large = self._presenting and root.winfo_screenwidth() >= 1000
        self._headline.configure(font=(FONT, 28 if large else 20, "bold"))
        self._reason_label.configure(font=(FONT, 16 if large else 12))
        self._clock_label.configure(font=("Consolas", 18 if large else 13, "bold"))
        self._present.configure(text="Exit  Esc" if self._presenting else "Present  F11")

    def start(self, event: tk.Event | None = None) -> None:
        selected_date, time_text = self._date.get(), self._time.get().strip()
        if (selected_date, time_text) == self._start_settings:
            return
        if not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", time_text):
            self._error.set("Enter a 24-hour time in HH:MM format, such as 07:45.")
            self._feedback.pack(anchor="w")
            self.time_entry.focus_set()
            return

        start_time = datetime.combine(self._dates[selected_date], time.fromisoformat(time_text))
        self._controller = TrafficController(start_time, self._history)
        if self._timer is not None:
            self.after_cancel(self._timer)
        self._feedback.pack_forget()
        self._error.set("")
        state = self._controller.snapshot()
        self.canvas.reset_traffic(state)
        self._begin_cycle(state)
        self._display(state)
        self._last_frame = monotonic()
        self._second_progress = 0.0
        self._timer = self.after(FRAME_MS, self._tick)
        self._start_settings = selected_date, time_text
        self._settings_changed()

    def _begin_cycle(self, state: IntersectionState) -> None:
        self._cycle_length = int((state.cycle_ends_at - state.cycle_started_at).total_seconds())
        self._checkpoints = [deepcopy(self.canvas._traffic)]
        self.next_cycle_button.configure(state="normal")
        # At cycle start, each red countdown gives the exact offset of its green.
        self._green_starts = {
            direction: 0 if signal.colour == "green" else signal.countdown
            for direction, signal in state.signals.items()
        }

    def _start_ambulance(self) -> None:
        if self._controller is None:
            self.start()
            if self._controller is None:
                return
        self._dragging = False
        self.canvas.ambulance_car = None
        state = self._controller.start_ambulance_demo(int(self._radius.get().split()[0]), track_in_lane=True)
        self._display(state)
        self.canvas.paint_cars()

    def _draw_markers(self, event=None) -> None:
        track = self.slider
        track.delete("all")
        if not self._green_starts or self._state.ambulance_stage:
            return
        bottom = max(19, track.winfo_height() - 18)
        step = (bottom - 18) / (self._cycle_length - 1)
        handle = bottom - self._position * step
        track.create_line(14, 18, 14, bottom, width=6, fill="#435675", capstyle="round")
        track.create_line(14, handle, 14, bottom, width=6, fill=BLUE, capstyle="round")
        for direction, second in self._green_starts.items():
            y = bottom - second * step
            active = self._state.signals[direction].colour != "red"
            colour = BLUE if active else MUTED
            if active:
                rounded(track, 34, y-15, 126, y+15, 12, fill="#303457")
            track.create_line(14, y, 29, y, fill=colour, width=2)
            track.create_text(44, y, text=direction.title(), anchor="w",
                              fill=colour, font=(FONT, 11, "bold" if active else "normal"))
        track.create_oval(5, handle-9, 23, handle+9, fill=BACKGROUND, outline=BLUE, width=3)

    def _step_slider(self, step):
        if self._controller:
            self._seek(max(0, min(self._cycle_length - 1, self._position + step)))

    def _scrub(self, event):
        if not self._dragging:
            return
        bottom = max(19, self.slider.winfo_height() - 18)
        fraction = max(0, min(1, (bottom - event.y) / (bottom - 18)))
        self._seek(round(fraction * (self._cycle_length - 1)))

    def _begin_drag(self, event) -> None:
        if self._controller is None or self._state.ambulance_stage:
            return
        self.slider.focus_set()
        if event.x >= 34:
            bottom = max(19, self.slider.winfo_height() - 18)
            for second in self._green_starts.values():
                y = bottom - second * (bottom - 18) / (self._cycle_length - 1)
                if abs(event.y - y) <= 15:
                    self._seek(second)
                    return
        self._dragging = True
        self._scrub(event)

    def _end_drag(self, event) -> None:
        self._scrub(event)
        self._last_frame = monotonic()
        self._dragging = False

    def _seek(self, value) -> None:
        target = int(value)
        if self._controller is None or self._state.ambulance_stage or target == self._position:
            return
        start = self._controller.snapshot().cycle_started_at
        self._controller = TrafficController(start, self._history)
        saved = min(target, len(self._checkpoints) - 1)
        state = self._controller.advance(saved)
        self.canvas._traffic = deepcopy(self._checkpoints[saved])
        # Simulate unseen seconds without drawing intermediate frames.
        for _ in range(saved, target):
            self.canvas.advance_traffic(1, state)
            self._checkpoints.append(deepcopy(self.canvas._traffic))
            state = self._controller.advance()
        self._display(state)
        self.canvas.paint_cars()
        self._second_progress = 0.0
        self._last_frame = monotonic()

    def _next_cycle(self) -> None:
        if self._controller is None or self._state.ambulance_stage:
            return
        state = self._state
        cycle_end = state.cycle_ends_at
        remaining_second = 1 - self._second_progress
        while state.simulated_time < cycle_end:
            self.canvas.advance_traffic(remaining_second, state)
            state = self._controller.advance()
            remaining_second = 1
        self._controller.ambulance_result = ""
        self._second_progress = 0.0
        self._begin_cycle(state)
        self._display(state)
        self.canvas.paint_cars()
        self._last_frame = monotonic()

    def _tick(self) -> None:
        if self._dragging:
            self._timer = self.after(FRAME_MS, self._tick)
            return
        now = monotonic()
        # Limit the distance cars can jump after the window stalls.
        elapsed = min(now - self._last_frame, 0.1)
        self._last_frame = now
        while elapsed > 0:
            stage = self._state.ambulance_stage
            clearing = stage.endswith(("_yellow", "_clearance"))
            if clearing:
                clock_speed = traffic_speed = CLEARANCE_REPLAY_SPEED
            else:
                clock_speed = AMBULANCE_REPLAY_SPEED if stage else 1
                traffic_speed = 1
            to_boundary = (1 - self._second_progress) / clock_speed
            step = min(elapsed, to_boundary)
            self.canvas.advance_traffic(step * traffic_speed, self._state)
            if elapsed < to_boundary:
                self._second_progress += step * clock_speed
                break
            elapsed -= step
            self._second_progress = 0.0
            car = self.canvas.ambulance_car
            lane_position = None if car is None else car.position * CLEARANCE_DISTANCE_METRES / AMBULANCE_CLEAR_POSITION
            state = self._controller.advance(ambulance_lane_position=lane_position)
            if not state.ambulance_stage:
                if state.cycle_started_at != self._state.cycle_started_at or self._state.ambulance_stage:
                    self._begin_cycle(state)
                elif self._position + 1 < len(self._checkpoints):
                    self.canvas._traffic = deepcopy(self._checkpoints[self._position + 1])
                else:
                    self._checkpoints.append(deepcopy(self.canvas._traffic))
            self._display(state)

        self.canvas.paint_cars()
        self._timer = self.after(FRAME_MS, self._tick)

    def _display(self, state: IntersectionState) -> None:
        was_replaying = bool(self._state.ambulance_stage) if hasattr(self, "_state") else None
        self._state = state
        self._position = int((state.simulated_time - state.cycle_started_at).total_seconds())
        replaying = bool(state.ambulance_stage)
        self._cycle_start.set(f"Started {state.cycle_started_at:%H:%M:%S}")
        self._progress.set("GPS replay" if replaying
                           else f"{self._position} / {self._cycle_length} s")
        if was_replaying != replaying:
            self.ambulance_button.configure(text="Demo running" if replaying else "Ambulance demo",
                                            state="disabled" if replaying else "normal")
            self.radius_dropdown.configure(state="disabled" if replaying else "readonly")
            self.next_cycle_button.configure(state="normal" if self._controller and not replaying else "disabled")
        self._clock.set(state.simulated_time.strftime("%a %d %b %H:%M:%S"))
        self._traffic_pattern.set("Ambulance GPS replay" if replaying else state.traffic_context)
        result = self._controller.ambulance_result if self._controller else ""
        self._reason.set(result or state.timing_explanation)
        self._draw_markers()
        self.canvas.show_state(state)

    def _close(self) -> None:
        if self._timer is not None:
            self.after_cancel(self._timer)
        self.winfo_toplevel().destroy()


def main() -> None:
    root = tk.Tk()
    try:
        TrafficSimulator(root)
    except (OSError, ValueError, KeyError) as error:
        messagebox.showerror("Traffic Signal Simulator", f"Could not load traffic data.\n\n{error}", parent=root)
        root.destroy()
        return
    root.mainloop()


if __name__ == "__main__":
    main()
