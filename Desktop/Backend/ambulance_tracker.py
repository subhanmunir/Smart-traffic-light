"""Replay a straight north-to-south ambulance route using simulated GPS fixes."""

from dataclasses import dataclass, field


DETECTION_RADII = (500, 1000)
CLEARANCE_DISTANCE_METRES = 100
SPEED_METRES_PER_SECOND = 60 / 3.6
SECONDS_BEFORE_DETECTION = 2
MAX_START_DISTANCE_METRES = max(DETECTION_RADII) + SECONDS_BEFORE_DETECTION * SPEED_METRES_PER_SECOND


@dataclass
class AmbulanceReplay:
    radius_metres: int
    distance_metres: float = field(init=False)
    waited_seconds: int = 0

    def __post_init__(self) -> None:
        self.distance_metres = self.radius_metres + SECONDS_BEFORE_DETECTION * SPEED_METRES_PER_SECOND

    @property
    def detected(self) -> bool:
        return self.distance_metres <= self.radius_metres + 1e-8

    @property
    def cleared(self) -> bool:
        return self.distance_metres <= -CLEARANCE_DISTANCE_METRES + 1e-8

    def advance(self, north_green: bool) -> None:
        """Produce the next fix, stopping at the line if north is not green."""
        if self.distance_metres == 0 and not north_green:
            self.waited_seconds += 1
        next_distance = self.distance_metres - SPEED_METRES_PER_SECOND
        if self.distance_metres >= 0 and not north_green:
            next_distance = max(0, next_distance)
        self.distance_metres = next_distance
