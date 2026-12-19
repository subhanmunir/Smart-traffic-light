"""Run the four-way signal simulation independently of any GUI."""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from operator import index
from typing import Literal

from traffic_data import DIRECTIONS, RouteRates, TrafficHistory, destination_totals, zone_name


MIN_GREEN_SECONDS = 15
MODERATE_GREEN_SECONDS = 30
MAX_GREEN_SECONDS = 40
YELLOW_SECONDS = 3
MODERATE_ARRIVALS = 10  # Cars per minute on the busiest approach.
HEAVY_ARRIVALS = 25


@dataclass(frozen=True)
class SignalState:
    """Countdown in seconds, with total and signal-controlled arrivals per minute."""

    colour: Literal["red", "yellow", "green"]
    countdown: int
    expected_arrivals: float
    green_duration: int
    controlled_arrivals: float = 0


@dataclass(frozen=True)
class IntersectionState:
    simulated_time: datetime
    cycle_started_at: datetime
    cycle_ends_at: datetime
    signals: dict[str, SignalState]
    reason: str
    traffic_context: str = ""
    timing_explanation: str = ""
    routes: dict[str, RouteRates] = field(default_factory=dict)


@dataclass(frozen=True)
class _ApproachPhase:
    starts_at: datetime
    green_ends_at: datetime
    ends_at: datetime
    green_duration: int
    expected_arrivals: float
    controlled_arrivals: float


@dataclass(frozen=True)
class _Cycle:
    starts_at: datetime
    ends_at: datetime
    phases: dict[str, _ApproachPhase]
    traffic_context: str
    timing_explanation: str
    routes: dict[str, RouteRates]

    @property
    def reason(self) -> str:
        return f"{self.starts_at:%A}, {self.starts_at:%H:%M}. {self.traffic_context}. {self.timing_explanation}"


class TrafficController:
    """Start at a chosen local datetime and advance by whole simulated seconds."""

    def __init__(self, start_time: datetime, history: TrafficHistory | None = None) -> None:
        self._history = TrafficHistory() if history is None else history
        self._now = start_time
        self._cycle = self._plan_cycle(start_time)
        self._preview: _Cycle | None = None

    def _plan_cycle(self, starts_at: datetime) -> _Cycle:
        average = self._history.lookup(starts_at)
        routes = average.routes
        arrivals = {direction: sum(rates) for direction, rates in routes.items()}
        controlled = {direction: rates.through + rates.right for direction, rates in routes.items()}
        peak = max(controlled.values())

        # The busiest approach reaches 30 seconds at moderate demand and 40 at heavy demand.
        moderate_share = min(peak / MODERATE_ARRIVALS, 1)
        heavy_progress = (peak - MODERATE_ARRIVALS) / (HEAVY_ARRIVALS - MODERATE_ARRIVALS)
        heavy_share = max(0, min(heavy_progress, 1))
        extra_green = (MODERATE_GREEN_SECONDS - MIN_GREEN_SECONDS) * moderate_share
        extra_green += (MAX_GREEN_SECONDS - MODERATE_GREEN_SECONDS) * heavy_share

        phases = {}
        phase_start = starts_at
        for direction in DIRECTIONS:
            demand = controlled[direction]
            share = demand / peak if peak else 0
            duration = MIN_GREEN_SECONDS + round(extra_green * share)
            green_end = phase_start + timedelta(seconds=duration)
            phase_end = green_end + timedelta(seconds=YELLOW_SECONDS)
            phases[direction] = _ApproachPhase(phase_start, green_end, phase_end, duration,
                                              arrivals[direction], demand)
            phase_start = phase_end

        if peak == 0:
            timing_explanation = f"Each approach gets {MIN_GREEN_SECONDS} seconds of green at minimum signal demand."
        else:
            leaders = [direction.title() for direction, demand in controlled.items() if demand == peak]
            longest_green = MIN_GREEN_SECONDS + round(extra_green)
            if len(leaders) == 1:
                subject = f"The {leaders[0].lower()} approach gets"
            else:
                names = ", ".join(leaders[:-1]) + " and " + leaders[-1]
                subject = f"{names} approaches each get"
            timing_explanation = (
                f"{subject} {longest_green} s of green for {peak:.1f} signal-controlled cars/min."
            )

        destinations = destination_totals(routes)
        destination = max(destinations, key=destinations.get)
        origin = max(arrivals, key=arrivals.get)
        total = sum(arrivals.values())
        if destinations[destination] > total / 2:
            share = destinations[destination] / total
            timing_explanation = f"{share:.0%} of trips head to the {zone_name(destination, average.context)}. {timing_explanation}"
        elif arrivals[origin] > total / 2:
            share = arrivals[origin] / total
            timing_explanation = f"{share:.0%} of trips leave the {zone_name(origin, average.context)}. {timing_explanation}"

        return _Cycle(starts_at, phase_start, phases, average.context, timing_explanation, routes)

    def _next_cycle(self) -> _Cycle:
        if self._preview is None:
            # Use the future start minute to count down to the next green.
            # The preview becomes active only when the current cycle ends.
            self._preview = self._plan_cycle(self._cycle.ends_at)
        return self._preview

    def snapshot(self) -> IntersectionState:
        """Return all four signal states without advancing the clock."""
        signals = {}
        for direction, phase in self._cycle.phases.items():
            if self._now < phase.starts_at:
                colour = "red"
                countdown_end = phase.starts_at
            elif self._now < phase.green_ends_at:
                colour = "green"
                countdown_end = phase.green_ends_at
            elif self._now < phase.ends_at:
                colour = "yellow"
                countdown_end = phase.ends_at
            else:
                colour = "red"
                countdown_end = self._next_cycle().phases[direction].starts_at

            countdown = int((countdown_end - self._now).total_seconds())
            signals[direction] = SignalState(colour, countdown, phase.expected_arrivals, phase.green_duration,
                                             phase.controlled_arrivals)

        return IntersectionState(
            simulated_time=self._now,
            cycle_started_at=self._cycle.starts_at,
            cycle_ends_at=self._cycle.ends_at,
            signals=signals,
            reason=self._cycle.reason,
            traffic_context=self._cycle.traffic_context,
            timing_explanation=self._cycle.timing_explanation,
            routes=self._cycle.routes,
        )

    def advance(self, seconds: int = 1) -> IntersectionState:
        """Advance by a nonnegative whole number of seconds and return the new state."""
        seconds = index(seconds)
        if seconds < 0:
            raise ValueError("seconds must be nonnegative")

        target = self._now + timedelta(seconds=seconds)
        while target >= self._cycle.ends_at:
            self._cycle = self._next_cycle()
            self._preview = None
            self._now = self._cycle.starts_at

        self._now = target
        return self.snapshot()
