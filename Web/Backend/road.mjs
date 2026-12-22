// The lane and movement rules mirror traffic_flow.py and IntersectionCanvas.
export class Random {
  constructor(words) {
    this.words = Uint32Array.from(words);
    this.index = 624;
  }
  word() {
    const a = this.words;
    if (this.index === 624) {
      for (let i = 0; i < 624; i++) {
        const bits = (a[i] & 0x80000000) | (a[(i + 1) % 624] & 0x7fffffff);
        a[i] = a[(i + 397) % 624] ^ (bits >>> 1) ^ ((bits & 1) ? 0x9908b0df : 0);
      }
      this.index = 0;
    }
    let n = a[this.index++];
    n ^= n >>> 11;
    n ^= (n << 7) & 0x9d2c5680;
    n ^= (n << 15) & 0xefc60000;
    return (n ^ (n >>> 18)) >>> 0;
  }
  random() { return ((this.word() >>> 5) * 67108864 + (this.word() >>> 6)) / 9007199254740992; }
  uniform(a,b) { return a + (b - a) * this.random(); }
  shuffle(items) {
    for (let i = items.length - 1; i > 0; i--) {
      const bits = 32 - Math.clz32(i + 1);
      let j;
      do { j = this.word() >>> (32 - bits); } while (j > i);
      [items[i], items[j]] = [items[j], items[i]];
    }
  }
}

export function slipStart([x,y,dx], radius) {
  return (dx ? Math.abs(x - 410) - 75 : Math.abs(y - 210) - 42) - radius;
}

function turn([x,y,dx,dy], position, start, radius, side) {
  if (position <= start) return [x + dx * position, y + dy * position];
  const distance = position - start;
  const angle = Math.min(distance / radius, Math.PI / 2);
  const forward = start + radius * Math.sin(angle);
  const sideways = radius * (1 - Math.cos(angle)) + Math.max(0, distance - radius * Math.PI / 2);
  return [x + dx * forward + side * dy * sideways, y + dy * forward - side * dx * sideways];
}

export function coordinates(path, position, movement, radius) {
  const [x,y,dx,dy] = path;
  if (movement === 0) return turn(path, position, slipStart(path, radius), radius, 1);
  if (movement === 2 && (dx ? Math.abs(y - 210) : Math.abs(x - 410)) <= 30) {
    const start = (dx ? Math.abs(x - 410) + 15 : Math.abs(y - 210) + 14) - 78;
    return turn(path, position, start, 78, -1);
  }
  return [x + dx * position, y + dy * position];
}

export class Road {
  constructor(scene, rates) {
    this.scene = scene;
    this.physics = scene.road;
    this.rng = new Random(scene.randomState);
    this.approaches = scene.lanes.map((paths, origin) => {
      const approach = {
        nextThrough: 0,
        credit: rates[origin].map(() => this.rng.random()),
        lanes: paths.map(() => ({cars: [], waiting: [], departure: 0, merge: 0, wasGreen: false})),
      };
      const arrivals = rates[origin].map(rate => rate * this.physics.INITIAL_QUEUE_SECONDS / 60);
      const counts = arrivals.map(Math.floor);
      const sum = values => values.reduce((a,b) => a + b, 0);
      const remainder = Math.floor(sum(arrivals) + .5) - sum(counts);
      [0,1,2].sort((a,b) => (arrivals[b] - counts[b]) - (arrivals[a] - counts[a]))
        .slice(0, remainder).forEach(i => { counts[i]++; });
      const initial = counts.flatMap((count, movement) => Array(count).fill(movement));
      this.rng.shuffle(initial);
      for (const movement of initial) {
        const lane = this.laneFor(approach, origin, movement);
        this.addCar(lane, -lane.cars.length * this.physics.CAR_SPACING, movement);
      }
      return approach;
    });
  }

  laneFor(approach, origin, movement) {
    const curb = this.scene.bypasses[origin][0];
    const count = approach.lanes.length;
    if (movement === 0) return approach.lanes[curb];
    if (movement === 2) return approach.lanes[count - 1 - curb];
    const lane = approach.lanes[approach.nextThrough];
    approach.nextThrough = (approach.nextThrough + 1) % count;
    return lane;
  }

  addCar(lane, p, movement) {
    const car = {p, movement, cruise: this.rng.uniform(this.physics.MIN_CAR_SPEED, this.physics.MAX_CAR_SPEED), speed: 0};
    lane.cars.push(car);
    return car;
  }

  insertAmbulance() {
    const index = this.scene.vehicle.AMBULANCE_LANE;
    const lane = this.approaches[0].lanes[index];
    const entrance = -this.scene.lanes[0][index][4];
    const car = this.addCar(lane, Math.min(entrance, (lane.cars.at(-1)?.p ?? Infinity) - this.physics.CAR_SPACING), 1);
    car.emergency = true;
    return car;
  }

  bypass(origin, seconds, hold) {
    const [index, receiving] = this.scene.bypasses[origin];
    const {SLIP_RADIUS: radius, YIELD_BEFORE_MERGE: before} = this.scene.vehicle;
    const path = this.scene.lanes[origin][index];
    const start = slipStart(path, radius);
    const merge = start + radius * Math.PI / 2;
    const [mx,my] = coordinates(path, merge, 0, radius);
    const receivingIndex = this.scene.bypasses[receiving][0];
    const [x,y,dx,dy] = this.scene.lanes[receiving][receivingIndex];
    const mergePosition = (mx - x) * dx + (my - y) * dy;
    const remaining = dx ? 410 - (mx - 410) * dx : 210 - (my - 210) * dy;
    const {MIN_CAR_SPEED: min, MAX_CAR_SPEED: max, CAR_SPACING: spacing} = this.physics;
    const gapAhead = spacing + (max - min) * remaining / min;
    const gapBehind = gapAhead + max * (seconds + before / min);
    const clear = !hold && this.approaches[receiving].lanes[receivingIndex].cars.every(car =>
      car.movement !== 1 || car.p - mergePosition <= -gapBehind || car.p - mergePosition >= gapAhead);
    // The slip lane starts diverging before the stop-line queue. Use the
    // fork entry, not the fully separated curve, to release turning cars.
    return {separate: start + 30, stop: merge - before, clear};
  }

  advance(seconds, rates, signals, hold) {
    while (seconds > 0) {
      const dt = Math.min(seconds, this.scene.vehicle.TRAFFIC_STEP_SECONDS);
      const bypasses = this.approaches.map((_, i) => this.bypass(i, dt, hold));
      this.approaches.forEach((approach, origin) => {
        rates[origin].forEach((rate, movement) => {
          const credit = approach.credit[movement] + rate * dt / 60;
          const count = Math.floor(credit + 1e-9);
          approach.credit[movement] = credit - count;
          for (let i = 0; i < count; i++) this.laneFor(approach, origin, movement).waiting.push(movement);
        });
        const entrance = -this.scene.lanes[origin][0][4] - this.scene.vehicle.CAR_RADIUS;
        const green = signals[origin].color === 'green';
        approach.lanes.forEach((lane, index) => {
          const bypass = index === this.scene.bypasses[origin][0] ? bypasses[origin] : null;
          this.advanceLane(lane, dt, green, bypass, entrance);
        });
      });
      seconds -= dt;
    }
  }

  advanceLane(lane, seconds, green, bypass, entrance) {
    const c = this.physics;
    if (green && !lane.wasGreen) lane.departure = this.rng.uniform(.15,.95);
    lane.wasGreen = green;
    lane.departure = Math.max(0, lane.departure - seconds);
    lane.merge = Math.max(0, lane.merge - seconds);
    const ahead = [Infinity, Infinity];
    for (const car of lane.cars) {
      const left = bypass !== null && car.movement === 0;
      const branch = Number(left);
      let lead = ahead[branch];
      if (bypass && car.p < bypass.separate && ahead[1 - branch] < bypass.separate + c.CAR_SPACING) {
        lead = Math.min(lead, ahead[1 - branch]);
      }
      const stop = left ? bypass.stop : 0;
      const mayEnter = left ? bypass.clear && !lane.merge : green && !lane.departure;
      const limit = Math.min(lead - c.CAR_SPACING, car.p <= stop && !mayEnter ? stop : Infinity);
      const gap = Math.max(0, limit - car.p);
      let target = Math.min(car.cruise, Math.sqrt(2 * c.BRAKING * gap));
      if (lead !== Infinity) target = Math.min(target, gap / c.FOLLOWING_TIME);
      if ((left && car.p >= stop - 125 && car.p <= stop + 45) || (car.movement === 2 && car.p >= -55 && car.p <= 180)) {
        target = Math.min(target, c.TURN_SPEED);
      }
      const speed = Math.max(car.speed - c.BRAKING * seconds, Math.min(target, car.speed + c.ACCELERATION * seconds));
      const distance = Math.min(gap, (speed + car.speed) * seconds / 2);
      if (car.p <= stop && car.p + distance > stop) {
        if (left) lane.merge = c.BYPASS_MERGE_HEADWAY_SECONDS;
        else lane.departure = this.rng.uniform(.8,1.45);
      }
      car.p += distance;
      car.speed = distance === gap ? 0 : speed;
      ahead[branch] = car.p;
    }
    lane.cars = lane.cars.filter(car => car.p < 630);
    if (lane.waiting.length && Math.min(...ahead) >= entrance + c.CAR_SPACING) {
      this.addCar(lane, entrance, lane.waiting.shift());
    }
  }

  checkpoint() {
    return structuredClone({approaches: this.approaches, words: this.rng.words, index: this.rng.index});
  }

  restore(checkpoint) {
    const state = structuredClone(checkpoint);
    this.approaches = state.approaches;
    this.rng.words = state.words;
    this.rng.index = state.index;
  }
}
