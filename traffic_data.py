"""Generate synthetic intersection traffic and look up weekly demand averages."""

import csv
import random
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from tempfile import NamedTemporaryFile


DIRECTIONS = ("north", "east", "south", "west")
TRAFFIC_ZONES = {
    "north": "School Zone",
    "east": "Commercial Zone",
    "south": "Main Highway",
    "west": "Residential Area",
}
DEFAULT_CSV = Path(__file__).resolve().with_name("traffic_data.csv")
DEFAULT_START_DATE = date(2026, 11, 2)
DEFAULT_SEED = 42
DAYS = 30
MINUTES_PER_DAY = 24 * 60
WEEKDAYS = range(5)


@dataclass(frozen=True)
class _TrafficPeak:
    context: str
    weekdays: range
    start: int
    peak: int
    end: int
    extra_arrivals: tuple[int, int, int, int]


# Times are minutes after midnight. Extra arrivals are ordered school,
# commercial, highway, and residential, matching DIRECTIONS.
_PEAKS = (
    _TrafficPeak("Residential morning commute", WEEKDAYS, 6 * 60, 6 * 60 + 45, 7 * 60 + 15, (2, 3, 7, 20)),
    _TrafficPeak("School drop-off", WEEKDAYS, 7 * 60 + 15, 7 * 60 + 45, 9 * 60, (24, 5, 6, 8)),
    _TrafficPeak("Office morning commute", WEEKDAYS, 9 * 60, 9 * 60 + 30, 11 * 60, (3, 21, 8, 5)),
    _TrafficPeak("School pickup", WEEKDAYS, 13 * 60, 14 * 60 + 30, 16 * 60, (22, 5, 6, 8)),
    _TrafficPeak("Highway evening rush", WEEKDAYS, 16 * 60, 17 * 60 + 30, 18 * 60 + 15, (3, 10, 21, 9)),
    _TrafficPeak("Residential evening trips", WEEKDAYS, 18 * 60 + 15, 18 * 60 + 40, 19 * 60, (1, 6, 7, 19)),
    _TrafficPeak("Commercial evening shopping", range(7), 19 * 60, 20 * 60, 22 * 60, (1, 22, 6, 8)),
)


def _arrival_rates(weekday: int, minute: int) -> tuple[str, tuple[float, ...]]:
    if minute < 6 * 60 or minute >= 23 * 60:
        return "Overnight traffic", (0.5, 1.2, 4.5, 1.5)

    baseline = (2, 5, 11, 4)
    for peak in _PEAKS:
        if weekday in peak.weekdays and peak.start <= minute < peak.end:
            # Traffic builds toward the peak and tapers afterward.
            rise = (minute - peak.start) / (peak.peak - peak.start)
            fall = (peak.end - minute) / (peak.end - peak.peak)
            intensity = min(rise, fall)
            rates = tuple(base + intensity * extra for base, extra in zip(baseline, peak.extra_arrivals))
            return peak.context, rates

    return "Regular traffic", baseline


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
            writer.writerow(("date", "time", *DIRECTIONS, "context"))

            for day_offset in range(DAYS):
                day = start_date + timedelta(days=day_offset)
                date_text = day.isoformat()
                weekday = day.weekday()
                day_factor = 0.85 + 0.30 * rng.random()

                for minute in range(MINUTES_PER_DAY):
                    hour, minute_in_hour = divmod(minute, 60)
                    context, rates = _arrival_rates(weekday, minute)
                    arrivals = [
                        int(rate * day_factor * (0.75 + 0.50 * rng.random()) + rng.random())
                        for rate in rates
                    ]
                    writer.writerow((date_text, f"{hour:02d}:{minute_in_hour:02d}", *arrivals, context))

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


class TrafficHistory:
    """Load a CSV once and reuse its weekday-and-minute averages."""

    def __init__(self, csv_path: str | Path = DEFAULT_CSV) -> None:
        arrivals_by_minute = defaultdict(list)
        contexts_by_minute = defaultdict(Counter)

        with Path(csv_path).open(encoding="utf-8", newline="") as csv_file:
            for row in csv.DictReader(csv_file):
                key = (date.fromisoformat(row["date"]).weekday(), row["time"])
                arrivals_by_minute[key].append(tuple(int(row[direction]) for direction in DIRECTIONS))
                contexts_by_minute[key][row["context"]] += 1

        self._averages = {}
        for key, samples in arrivals_by_minute.items():
            north, east, south, west = (sum(counts) / len(samples) for counts in zip(*samples))
            context = contexts_by_minute[key].most_common(1)[0][0]
            self._averages[key] = TrafficAverage(north, east, south, west, context, len(samples))

    def lookup(self, when: datetime) -> TrafficAverage:
        """Return the average for the datetime's weekday and minute, ignoring seconds."""
        minute = f"{when.hour:02d}:{when.minute:02d}"
        return self._averages[when.weekday(), minute]


if __name__ == "__main__":
    path = generate_csv()
    print(f"Wrote {DAYS * MINUTES_PER_DAY:,} traffic records to {path}")
