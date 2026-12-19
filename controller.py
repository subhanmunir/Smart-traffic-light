"""Run the four-way signal simulation independently of any GUI."""

from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from operator import index
from math import ceil
from typing import Literal

from traffic_data import DIRECTIONS, RouteRates, TrafficHistory, destination_totals, zone_name
from ambulance_tracker import AmbulanceReplay, DETECTION_RADII, SPEED_METRES_PER_SECOND


MIN_GREEN_SECONDS = 15
MODERATE_GREEN_SECONDS = 30
MAX_GREEN_SECONDS = 40
YELLOW_SECONDS = 3
DEMO_CLEARANCE_SECONDS = 2
AMBULANCE_LANE_ENTRY_METRES = 100
MODERATE_ARRIVALS = 10  # Cars per minute on the busiest approach.
HEAVY_ARRIVALS = 25


@dataclass(frozen=True)
class SignalState:
    """Countdown in seconds, with total and signal-controlled arrivals per minute."""

    colour: Literal["red", "yellow", "green"]
    countdown: int | None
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
    ambulance_stage: str = ""
    ambulance_distance: float | None = None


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
        self._ambulance: AmbulanceReplay | None = None
        self._ambulance_stage = ""
        self._clearance_signal: str | None = None
        self._stage_remaining = 0
        self.ambulance_result = ""
        self._track_ambulance_in_lane = False
        self._ambulance_entered_lane = False

    def start_ambulance_demo(self, radius_metres: int, *, track_in_lane: bool = False) -> IntersectionState:
        if radius_metres not in DETECTION_RADII:
            raise ValueError("Choose a 500 m or 1000 m detection radius.")
        if self._ambulance is None:
            self._ambulance = AmbulanceReplay(radius_metres)
            self._track_ambulance_in_lane = track_in_lane
            self._ambulance_entered_lane = False
            self._ambulance_stage = "approaching"
            self.ambulance_result = ""
        return self.snapshot()

    def _begin_preemption(self, state: IntersectionState) -> None:
        if state.signals["north"].colour == "green":
            self._ambulance_stage = "priority"
            return
        for direction, signal in state.signals.items():
            if signal.colour in ("green", "yellow"):
                self._clearance_signal = direction
                self._ambulance_stage = "entry_yellow"
                self._stage_remaining = YELLOW_SECONDS if signal.colour == "green" else signal.countdown
                return
        self._ambulance_stage = "entry_clearance"
        self._stage_remaining = DEMO_CLEARANCE_SECONDS

    def _advance_ambulance(self, ambulance_lane_position: float | None) -> None:
        ambulance = self._ambulance
        stage = self._ambulance_stage
        if stage == "approaching":
            state = self._normal_snapshot()
            ambulance.advance(state.signals["north"].colour == "green")
            # An alert on the last yellow second must not open the next normal phase.
            if ambulance.detected and any(s.colour == "yellow" and s.countdown == 1
                                         for s in state.signals.values()):
                self._now += timedelta(seconds=1)
                self._ambulance_stage = "entry_clearance"
                self._stage_remaining = DEMO_CLEARANCE_SECONDS
            else:
                self._advance_normal(self._now + timedelta(seconds=1))
                if ambulance.detected:
                    self._begin_preemption(self._normal_snapshot())
            return

        self._now += timedelta(seconds=1)
        if stage == "priority":
            if self._track_ambulance_in_lane and (self._ambulance_entered_lane or
                    ambulance.distance_metres <= AMBULANCE_LANE_ENTRY_METRES + 1e-8):
                if ambulance_lane_position is None:
                    return
                self._ambulance_entered_lane = True
                ambulance.distance_metres = -ambulance_lane_position
            else:
                ambulance.advance(north_green=True)
            if ambulance.cleared:
                self._ambulance_stage = "exit_yellow"
                self._stage_remaining = YELLOW_SECONDS
            return

        if stage.startswith("entry_"):
            ambulance.advance(north_green=False)
        self._stage_remaining -= 1
        if self._stage_remaining:
            return
        if stage == "entry_yellow":
            self._ambulance_stage = "entry_clearance"
            self._stage_remaining = DEMO_CLEARANCE_SECONDS
        elif stage == "entry_clearance":
            self._ambulance_stage = "priority"
        elif stage == "exit_yellow":
            self._ambulance_stage = "exit_clearance"
            self._stage_remaining = DEMO_CLEARANCE_SECONDS
        else:
            self.ambulance_result = "Ambulance cleared · normal signals resumed"
            self._ambulance = None
            self._ambulance_stage = ""
            self._cycle = self._plan_cycle(self._now)
            self._preview = None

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
        state = self._normal_snapshot()
        ambulance = self._ambulance
        if ambulance is None:
            return state

        stage = self._ambulance_stage
        distance = ambulance.distance_metres
        signals = state.signals
        if stage != "approaching":
            signals = {direction: replace(signal, colour="red", countdown=None)
                       for direction, signal in signals.items()}
            if stage == "priority":
                signals["north"] = replace(signals["north"], colour="green")
            elif stage.endswith("yellow"):
                direction = self._clearance_signal if stage == "entry_yellow" else "north"
                signals[direction] = replace(signals[direction], colour="yellow", countdown=self._stage_remaining)
        if stage.startswith("exit_"):
            status = "Ambulance clear · restoring normal signals"
        elif distance < 0:
            status = "Ambulance crossing · north green held"
        elif distance == 0 and stage != "priority":
            status = "Ambulance waiting at the stop line"
        elif self._track_ambulance_in_lane and stage == "priority" and (
                self._ambulance_entered_lane or distance <= AMBULANCE_LANE_ENTRY_METRES + 1e-8):
            status = "Ambulance in north lane · green held"
        else:
            label = {"approaching": "Ambulance approaching", "priority": "North green held"}.get(
                stage, "Clearing the intersection")
            status = f"{label} · {round(distance)} m north · ETA {ceil(distance / SPEED_METRES_PER_SECOND)} s"
        return replace(state, signals=signals, timing_explanation=status, ambulance_stage=stage,
                       ambulance_distance=None if ambulance.cleared else distance)

    def _normal_snapshot(self) -> IntersectionState:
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

    def advance(self, seconds: int = 1, *, ambulance_lane_position: float | None = None) -> IntersectionState:
        """Advance by a nonnegative whole number of seconds and return the new state."""
        seconds = index(seconds)
        if seconds < 0:
            raise ValueError("seconds must be nonnegative")

        target = self._now + timedelta(seconds=seconds)
        while self._ambulance is not None and self._now < target:
            self._advance_ambulance(ambulance_lane_position)
        if self._ambulance is None:
            self._advance_normal(target)
        return self.snapshot()

    def _advance_normal(self, target: datetime) -> None:
        while target >= self._cycle.ends_at:
            self._cycle = self._next_cycle()
            self._preview = None
            self._now = self._cycle.starts_at

        self._now = target
