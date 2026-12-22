"""Generate synthetic trips and look up weekly intersection demand."""

import csv
import random
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import NamedTuple


DIRECTIONS = ("north", "east", "south", "west")
TRAFFIC_ZONES = {
    "north": "School Zone",
    "east": "Commercial Zone",
    "south": "Main Highway",
    "west": "Residential Area",
}
DEFAULT_CSV = Path(__file__).resolve().parents[1] / "frontend" / "traffic_data.csv"
DEFAULT_START_DATE = date(2026, 11, 2)
DEFAULT_SEED = 42
DAYS = 30
MINUTES_PER_DAY = 24 * 60
WEEKDAYS = range(5)
WEEKENDS = range(5, 7)
OFFICE_RUSHES = ("Office arrival rush", "Office departure rush")
MOVEMENTS = ("left", "through", "right")
DESTINATIONS = {
    origin: {movement: DIRECTIONS[(i + offset) % len(DIRECTIONS)]
             for offset, movement in enumerate(MOVEMENTS, 1)}
    for i, origin in enumerate(DIRECTIONS)
}
ROUTE_COLUMNS = {
    origin: tuple(f"{origin}_to_{destination}" for destination in DESTINATIONS[origin].values())
    for origin in DIRECTIONS
}


class RouteRates(NamedTuple):
    """Cars per minute arriving from one approach, ordered by movement."""

    left: float
    through: float
    right: float


def destination_totals(routes: dict[str, RouteRates]) -> dict[str, float]:
    totals = dict.fromkeys(DIRECTIONS, 0.0)
    for origin, rates in routes.items():
        for destination, rate in zip(DESTINATIONS[origin].values(), rates):
            totals[destination] += rate
    return totals


def zone_name(direction: str, context: str) -> str:
    if direction == "east" and context in OFFICE_RUSHES:
        return "Office District"
    return TRAFFIC_ZONES[direction]


@dataclass(frozen=True)
class _TrafficPeak:
    context: str
    weekdays: range
    start: int
    peak: int
    end: int
    trips: tuple[tuple[float, ...], ...]


# Trip tables use origin rows and destination columns in north, east, south,
# west order. Trips within the same district stay outside this intersection.
_REGULAR = (
    (0, 2, 4, 1.5),
    (1.5, 0, 3, 2),
    (3, 4, 0, 2.5),
    (2.5, 3, 3, 0),
)
_OVERNIGHT = (
    (0, 0.2, 2.8, 0.2),
    (0.2, 0, 0.7, 0.3),
    (2.2, 0.5, 0, 0.5),
    (0.2, 0.4, 0.8, 0),
)

# Times are minutes after midnight. Each scenario reaches these rates at its peak.
_PEAKS = (
    _TrafficPeak("Residential morning commute", WEEKDAYS, 6 * 60, 6 * 60 + 45, 7 * 60 + 15, (
        (0, 3, 3, 0.8), (1.5, 0, 2, 0.9), (1.5, 3, 0, 1.4), (4, 20, 14, 0),
    )),
    _TrafficPeak("School drop-off", WEEKDAYS, 7 * 60 + 15, 7 * 60 + 45, 9 * 60, (
        (0, 0.6, 1, 0.5), (15, 0, 2, 1), (22, 2, 0, 1.5), (16, 2, 2, 0),
    )),
    _TrafficPeak(OFFICE_RUSHES[0], WEEKDAYS, 9 * 60, 9 * 60 + 30, 11 * 60, (
        (0, 13, 2, 1), (1, 0, 1, 1), (2, 18, 0, 2), (2, 21, 3, 0),
    )),
    _TrafficPeak("Commercial rush", WEEKENDS, 12 * 60, 14 * 60, 17 * 60, (
        (0, 7, 1.5, 1.5), (1, 0, 2, 1.5), (2, 14, 0, 3), (2, 18, 2, 0),
    )),
    _TrafficPeak("School pickup", WEEKDAYS, 13 * 60, 14 * 60 + 30, 16 * 60, (
        (0, 1.5, 2.5, 1.5), (13, 0, 2, 2), (19, 3, 0, 2), (15, 2, 3, 0),
    )),
    _TrafficPeak(OFFICE_RUSHES[1], WEEKDAYS, 16 * 60, 16 * 60 + 35, 17 * 60, (
        (0, 1.2, 2, 1), (5.5, 0, 17, 23), (1.5, 1.5, 0, 2.5), (1, 2, 1.5, 0),
    )),
    _TrafficPeak("Highway evening rush", WEEKDAYS, 17 * 60, 17 * 60 + 30, 18 * 60 + 15, (
        (0, 2, 21, 2), (1.5, 0, 19, 2), (1.6, 2, 0, 1.8), (1.8, 2, 15, 0),
    )),
    _TrafficPeak("Residential evening trips", WEEKDAYS, 18 * 60 + 15, 18 * 60 + 40, 19 * 60, (
        (0, 1.5, 2, 12), (1, 0, 2.5, 19), (2, 1.5, 0, 16), (1, 1.5, 1.5, 0),
    )),
    _TrafficPeak("Commercial rush", range(7), 19 * 60, 20 * 60, 22 * 60, (
        (0, 10, 1.5, 1), (1, 0, 1.5, 1.5), (2, 16, 0, 2.5), (2, 20, 3, 0),
    )),
)


def _trip_table(weekday: int, minute: int) -> tuple[str, tuple[tuple[float, ...], ...]]:
    if minute < 6 * 60 or minute >= 23 * 60:
        return "Overnight traffic", _OVERNIGHT

    for peak in _PEAKS:
        if weekday in peak.weekdays and peak.start <= minute < peak.end:
            rise = (minute - peak.start) / (peak.peak - peak.start)
            fall = (peak.end - minute) / (peak.end - peak.peak)
            intensity = min(rise, fall)
            trips = tuple(tuple(base + intensity * (target - base) for base, target in zip(base_row, peak_row))
                          for base_row, peak_row in zip(_REGULAR, peak.trips))
            # During the build-up and taper, display regular traffic until the
            # scenario accounts for most of the simulated activity.
            context = peak.context if intensity >= 0.6 else "Regular traffic"
            return context, trips

    return "Regular traffic", _REGULAR


def _route_rates(table: tuple[tuple[float, ...], ...]) -> dict[str, RouteRates]:
    return {
        origin: RouteRates(*(row[DIRECTIONS.index(destination)] for destination in DESTINATIONS[origin].values()))
        for origin, row in zip(DIRECTIONS, table)
    }


def generate_csv(
    output_path: str | Path = DEFAULT_CSV,
    *,
    start_date: date = DEFAULT_START_DATE,
    seed: int = DEFAULT_SEED,
) -> Path:
    """Write 30 consecutive days of minute records and return the CSV path."""
    output_path = Path(output_path)
    rng = random.Random(seed)
    csv_file = NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="", dir=output_path.parent, delete=False
    )
    temp_path = Path(csv_file.name)

    try:
        with csv_file:
            writer = csv.writer(csv_file)
            route_columns = tuple(column for columns in ROUTE_COLUMNS.values() for column in columns)
            writer.writerow(("date", "time", *DIRECTIONS, "context", *route_columns))

            for day_offset in range(DAYS):
                day = start_date + timedelta(days=day_offset)
                date_text = day.isoformat()
                weekday = day.weekday()
                day_factor = 0.85 + 0.30 * rng.random()

                for minute in range(MINUTES_PER_DAY):
                    hour, minute_in_hour = divmod(minute, 60)
                    context, table = _trip_table(weekday, minute)
                    trips = [
                        tuple(int(rate * day_factor * (0.85 + 0.30 * rng.random()) + rng.random())
                              for rate in rates)
                        for rates in _route_rates(table).values()
                    ]
                    writer.writerow((date_text, f"{hour:02d}:{minute_in_hour:02d}", *(sum(row) for row in trips),
                                     context, *(count for row in trips for count in row)))

        temp_path.replace(output_path)
    finally:
        temp_path.unlink(missing_ok=True)

    return output_path


@dataclass(frozen=True)
class TrafficAverage:
    """Average arrivals per minute, grouped by weekday and time."""

    north: float
    east: float
    south: float
    west: float
    context: str
    sample_count: int
    routes: dict[str, RouteRates]


class TrafficHistory:
    """Load a CSV once and reuse its weekday-and-minute averages."""

    def __init__(self, csv_path: str | Path = DEFAULT_CSV) -> None:
        route_sums = defaultdict(lambda: [0.0] * (len(DIRECTIONS) * len(MOVEMENTS)))
        contexts_by_minute = defaultdict(Counter)

        with Path(csv_path).open(encoding="utf-8", newline="") as csv_file:
            reader = csv.DictReader(csv_file)
            columns = {column for group in ROUTE_COLUMNS.values() for column in group}
            available = columns.intersection(reader.fieldnames or ())
            if available and available != columns:
                raise ValueError("Traffic data must include all origin-to-destination columns.")
            for row in reader:
                key = (date.fromisoformat(row["date"]).weekday(), row["time"])
                if available:
                    trips = [int(row[column]) for group in ROUTE_COLUMNS.values() for column in group]
                    if any(count < 0 for count in trips):
                        raise ValueError("Trip counts cannot be negative.")
                else:
                    # Older files recorded only approach totals. Keep their
                    # volumes and use the time-of-day profile to split destinations.
                    hour, minute = (int(part) for part in row["time"].split(":"))
                    _, table = _trip_table(key[0], hour * 60 + minute)
                    totals = {origin: int(row[origin]) for origin in DIRECTIONS}
                    if any(count < 0 for count in totals.values()):
                        raise ValueError("Approach counts cannot be negative.")
                    trips = [rate * totals[origin] / sum(rates)
                             for origin, rates in _route_rates(table).items() for rate in rates]
                counts = route_sums[key]
                for index, trips_at_minute in enumerate(trips):
                    counts[index] += trips_at_minute
                contexts_by_minute[key][row["context"]] += 1

        self._averages = {}
        for key, counts in route_sums.items():
            contexts = contexts_by_minute[key]
            sample_count = sum(contexts.values())
            routes = {
                origin: RouteRates(*(count / sample_count for count in counts[i : i + len(MOVEMENTS)]))
                for i, origin in zip(range(0, len(counts), len(MOVEMENTS)), DIRECTIONS)
            }
            context = contexts.most_common(1)[0][0]
            self._averages[key] = TrafficAverage(*(sum(rates) for rates in routes.values()), context,
                                                 sample_count, routes)

    def lookup(self, when: datetime) -> TrafficAverage:
        """Return the average for the datetime's weekday and minute, ignoring seconds."""
        minute = f"{when.hour:02d}:{when.minute:02d}"
        return self._averages[when.weekday(), minute]


if __name__ == "__main__":
    path = generate_csv()
    print(f"Wrote {DAYS * MINUTES_PER_DAY:,} traffic records to {path}")
