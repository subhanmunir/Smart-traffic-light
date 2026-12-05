"""Distribute approach traffic and advance cars along their routes."""

from dataclasses import dataclass, field
from random import Random


MIN_CAR_SPEED = 94  # Map units per simulated second.
MAX_CAR_SPEED = 132
CAR_SPACING = 14


@dataclass
class Car:
    position: float
    speed: float
    turns: bool


@dataclass
class LaneTraffic:
    """Car positions increase from the entrance toward the stop line at zero."""

    rng: Random
    cars: list[Car] = field(default_factory=list)
    _waiting_to_enter: int = 0
    _departure_delay: float = 0.0
    _was_green: bool = False

    def add_car(self, position: float) -> None:
        self.cars.append(Car(position, self.rng.uniform(MIN_CAR_SPEED, MAX_CAR_SPEED),
                             self.rng.random() < 0.4))

    def advance(self, seconds: float, arrivals: int, green: bool,
                entrance: float, exit_at: float) -> None:
        self._waiting_to_enter += arrivals
        if green and not self._was_green:
            self._departure_delay = self.rng.uniform(0.15, 0.95)
        self._was_green = green
        self._departure_delay = max(0.0, self._departure_delay - seconds)

        # Work front to back so that following cars keep their distance.
        ahead = float("inf")
        for car in self.cars:
            destination = min(car.position + car.speed * seconds, ahead - CAR_SPACING)
            if car.position <= 0 < destination:
                if green and not self._departure_delay:
                    self._departure_delay = self.rng.uniform(0.8, 1.45)
                else:
                    destination = 0.0
            car.position = destination
            ahead = destination

        self.cars = [car for car in self.cars if car.position < exit_at]
        # Cars that cannot fit in the visible lane wait beyond the edge of the map.
        if self._waiting_to_enter and (not self.cars or self.cars[-1].position >= entrance + CAR_SPACING):
            self.add_car(entrance)
            self._waiting_to_enter -= 1


class ApproachTraffic:
    """Share the recorded arrival rate across the approach's lanes."""

    def __init__(self, lane_count: int, starting_cars: int = 0, *, rng: Random | None = None) -> None:
        rng = Random() if rng is None else rng
        per_lane, remainder = divmod(starting_cars, lane_count)
        self.lanes: list[LaneTraffic] = []
        for lane_index in range(lane_count):
            lane = LaneTraffic(rng)
            for car_index in range(per_lane + (lane_index < remainder)):
                lane.add_car(-car_index * CAR_SPACING)
            self.lanes.append(lane)
        self._arrival_credit = 0.0
        self._next_lane = remainder

    def advance(self, seconds: float, arrivals_per_minute: float, green: bool,
                entrance: float, exit_at: float) -> None:
        self._arrival_credit += arrivals_per_minute * seconds / 60
        arrivals = int(self._arrival_credit + 1e-9)
        self._arrival_credit -= arrivals
        lane_count = len(self.lanes)
        per_lane, remainder = divmod(arrivals, lane_count)

        for offset in range(lane_count):
            lane = self.lanes[(self._next_lane + offset) % lane_count]
            lane.advance(seconds, per_lane + (offset < remainder), green, entrance, exit_at)

        self._next_lane = (self._next_lane + remainder) % lane_count
