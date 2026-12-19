"""Distribute approach traffic and advance cars along their routes."""

from collections import deque
from dataclasses import dataclass, field
from math import sqrt
from random import Random

from traffic_data import MOVEMENTS, RouteRates


MIN_CAR_SPEED = 75  # Map units per simulated second.
MAX_CAR_SPEED = 105
TURN_SPEED = 44
ACCELERATION = 52
BRAKING = 110
FOLLOWING_TIME = 0.45
CAR_SPACING = 17
BYPASS_MERGE_HEADWAY_SECONDS = 0.8
INITIAL_QUEUE_SECONDS = 20
NO_TRIPS = RouteRates(0, 0, 0)


@dataclass
class Car:
    position: float
    cruise_speed: float
    movement: str
    speed: float = 0.0


@dataclass(frozen=True)
class Bypass:
    separate_at: float
    yield_at: float
    merge_clear: bool


@dataclass
class LaneTraffic:
    """Car positions increase from the entrance toward the junction."""

    rng: Random
    cars: list[Car] = field(default_factory=list)
    waiting: deque[str] = field(default_factory=deque)
    _departure_delay: float = 0.0
    _was_green: bool = False
    _merge_delay: float = 0.0

    def add_car(self, position: float, movement: str) -> None:
        self.cars.append(Car(position, self.rng.uniform(MIN_CAR_SPEED, MAX_CAR_SPEED), movement))

    def advance(self, seconds: float, green: bool,
                entrance: float, exit_at: float, bypass: Bypass | None = None) -> None:
        if green and not self._was_green:
            self._departure_delay = self.rng.uniform(0.15, 0.95)
        self._was_green = green
        self._departure_delay = max(0.0, self._departure_delay - seconds)
        self._merge_delay = max(0.0, self._merge_delay - seconds)

        # Traffic queues together up to the fork, then follows its own lane.
        ahead = {False: float("inf"), True: float("inf")}
        for car in self.cars:
            turns_left = bypass is not None and car.movement == "left"
            lead = ahead[turns_left]
            if (bypass is not None and car.position < bypass.separate_at
                    and ahead[not turns_left] < bypass.separate_at + CAR_SPACING):
                lead = min(lead, ahead[not turns_left])
            stop_at = bypass.yield_at if turns_left else 0.0
            may_enter = ((bypass.merge_clear and not self._merge_delay) if turns_left
                         else green and not self._departure_delay)
            limit = lead - CAR_SPACING
            if car.position <= stop_at and not may_enter:
                limit = min(limit, stop_at)
            remaining = max(0, limit - car.position)
            target_speed = min(car.cruise_speed, sqrt(2 * BRAKING * remaining))
            if lead < float("inf"):
                target_speed = min(target_speed, remaining / FOLLOWING_TIME)
            if ((turns_left and stop_at - 125 <= car.position <= stop_at + 45)
                    or (car.movement == "right" and -55 <= car.position <= 180)):
                target_speed = min(target_speed, TURN_SPEED)
            speed = max(car.speed - BRAKING * seconds, min(target_speed, car.speed + ACCELERATION * seconds))
            distance = min(remaining, (car.speed + speed) * seconds / 2)
            destination = car.position + distance
            if car.position <= stop_at < destination:
                if turns_left:
                    self._merge_delay = BYPASS_MERGE_HEADWAY_SECONDS
                else:
                    self._departure_delay = self.rng.uniform(0.8, 1.45)
            car.position = destination
            car.speed = 0 if distance == remaining else speed
            ahead[turns_left] = destination

        self.cars = [car for car in self.cars if car.position < exit_at]
        # Cars that cannot fit in the visible lane wait beyond the edge of the map.
        last_position = min(ahead.values())
        if self.waiting and last_position >= entrance + CAR_SPACING:
            self.add_car(entrance, self.waiting.popleft())


class ApproachTraffic:
    """Assign recorded movements to lanes and preserve destinations in the queue."""

    def __init__(self, lane_count: int, curb_lane: int, rates: RouteRates = NO_TRIPS, *,
                 rng: Random | None = None) -> None:
        rng = Random() if rng is None else rng
        self.lanes = [LaneTraffic(rng) for _ in range(lane_count)]
        self._curb_lane = curb_lane
        self._right_lane = lane_count - 1 - curb_lane
        self._next_through_lane = 0
        self._arrival_credit = {movement: rng.random() for movement in MOVEMENTS}

        initial_arrivals = [rate * INITIAL_QUEUE_SECONDS / 60 for rate in rates]
        counts = [int(arrivals) for arrivals in initial_arrivals]
        remainder = int(sum(initial_arrivals) + 0.5) - sum(counts)
        order = sorted(range(len(counts)), key=lambda i: initial_arrivals[i] - counts[i], reverse=True)
        for index in order[:remainder]:
            counts[index] += 1
        starting = [movement for movement, count in zip(MOVEMENTS, counts) for _ in range(count)]
        rng.shuffle(starting)
        for movement in starting:
            lane = self._lane_for(movement)
            lane.add_car(-len(lane.cars) * CAR_SPACING, movement)

    def _lane_for(self, movement: str) -> LaneTraffic:
        if movement == "left":
            return self.lanes[self._curb_lane]
        if movement == "right":
            return self.lanes[self._right_lane]
        lane = self.lanes[self._next_through_lane]
        self._next_through_lane = (self._next_through_lane + 1) % len(self.lanes)
        return lane

    def advance(self, seconds: float, rates: RouteRates, green: bool,
                entrance: float, exit_at: float, bypass: Bypass) -> None:
        for movement, rate in zip(MOVEMENTS, rates):
            credit = self._arrival_credit[movement] + rate * seconds / 60
            count = int(credit + 1e-9)
            self._arrival_credit[movement] = credit - count
            for _ in range(count):
                self._lane_for(movement).waiting.append(movement)

        for index, lane in enumerate(self.lanes):
            lane.advance(seconds, green, entrance, exit_at, bypass if index == self._curb_lane else None)
