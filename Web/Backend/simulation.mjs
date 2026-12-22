import {Road} from './road.mjs';

export const directions = ['North', 'East', 'South', 'West'];
export const zoneNames = ['School Zone', 'Commercial Zone', 'Main Highway', 'Residential Area'];
export const destination = (origin, movement) => (origin + movement + 1) % 4;
const yellow = 3;
const replaySpeed = 60 / 3.6;

function key(timestamp) {
  const date = new Date(timestamp);
  return [date.getUTCDay(), date.getUTCHours() * 60 + date.getUTCMinutes()].join(':');
}

export function readHistory(csv) {
  const groups = new Map();
  const dates = new Set();
  const [header, ...rows] = csv.trim().split(/\r?\n/);
  const columns = header.split(',');
  const routes = directions.flatMap((name, origin) => [0, 1, 2].map(movement =>
    columns.indexOf(`${name.toLowerCase()}_to_${directions[destination(origin, movement)].toLowerCase()}`)));
  if (routes.includes(-1)) throw new Error('Traffic data is missing route counts.');
  for (const row of rows) {
    const fields = row.split(',');
    const [date, time, , , , , context] = fields;
    dates.add(date);
    const slot = key(Date.parse(`${date}T${time}:00Z`));
    if (!groups.has(slot)) groups.set(slot, {counts: Array(12).fill(0), n: 0, contexts: new Map()});
    const group = groups.get(slot);
    routes.forEach((column, i) => { group.counts[i] += Number(fields[column]); });
    group.n++;
    group.contexts.set(context, (group.contexts.get(context) ?? 0) + 1);
  }
  if (!dates.size) throw new Error('Traffic data has no dates.');
  return {
    dates: [...dates].sort(),
    lookup(timestamp) {
      const group = groups.get(key(timestamp));
      if (!group) throw new Error('No traffic data for this time.');
      const context = [...group.contexts].sort((a, b) => b[1] - a[1])[0][0];
      return {rates: directions.map((_, i) => group.counts.slice(3 * i, 3 * i + 3).map(n => n / group.n)), context};
    },
  };
}

function roundEven(n) {
  const whole = Math.floor(n);
  return n - whole === 0.5 ? whole + whole % 2 : Math.round(n);
}

export function planCycle(history, timestamp) {
  const {rates, context} = history.lookup(timestamp);
  const demand = rates.map(([, straight, right]) => straight + right);
  const peak = Math.max(...demand);
  const extra = 15 * Math.min(peak / 10, 1) + 10 * Math.max(0, Math.min((peak - 10) / 15, 1));
  let duration = 0;
  const phases = demand.map(rate => {
    const green = 15 + (peak ? roundEven(extra * (rate / peak)) : 0);
    const phase = {start: duration, green};
    duration += green + yellow;
    return phase;
  });
  return {timestamp, duration, phases, rates, context};
}

export class Simulator {
  constructor(history, timestamp, scene) {
    this.history = history;
    this.time = timestamp;
    this.cycle = planCycle(history, timestamp);
    this.road = new Road(scene, this.cycle.rates);
    this.scene = scene;
    this.ambulance = null;
    this.status = '';
    this.fraction = 0;
    this.beginCycle();
  }

  beginCycle() {
    this.nextPlan = planCycle(this.history, this.cycle.timestamp + this.cycle.duration * 1000);
    this.checkpoints = [this.road.checkpoint()];
  }

  get cycleElapsed() { return (this.time - this.cycle.timestamp) / 1000; }

  get signals() {
    const demo = this.ambulance;
    if (demo && demo.stage !== 'approaching') {
      return directions.map((_, i) => {
        if (demo.stage === 'priority' && i === 0) return {color: 'green', seconds: null};
        if (demo.stage.endsWith('Yellow') && i === demo.leaving) return {color: 'yellow', seconds: Math.ceil(demo.remaining)};
        return {color: 'red', seconds: null};
      });
    }
    return this.normalSignals();
  }

  normalSignals() {
    const elapsed = this.cycleElapsed;
    return this.cycle.phases.map(({start, green}, i) => {
      if (elapsed < start) return {color: 'red', seconds: Math.ceil(start - elapsed)};
      if (elapsed < start + green) return {color: 'green', seconds: Math.ceil(start + green - elapsed)};
      if (elapsed < start + green + yellow) return {color: 'yellow', seconds: Math.ceil(start + green + yellow - elapsed)};
      return {color: 'red', seconds: Math.ceil(this.cycle.duration - elapsed + this.nextPlan.phases[i].start)};
    });
  }

  startAmbulance(radius) {
    if (this.ambulance || ![500, 1000].includes(radius)) return;
    for (const lane of this.road.approaches[0].lanes) {
      for (const car of lane.cars) delete car.emergency;
    }
    this.status = '';
    this.ambulance = {stage: 'approaching', radius, distance: radius + 2 * replaySpeed, car: null};
  }

  beginPreemption(signals) {
      const demo = this.ambulance;
      const active = signals.findIndex(signal => signal.color !== 'red');
      if (signals[0].color === 'green') demo.stage = 'priority';
      else if (active >= 0) {
        demo.stage = 'entryYellow';
        demo.leaving = active;
        demo.remaining = signals[active].color === 'green' ? yellow
          : signals[active].seconds;
      } else Object.assign(demo, {stage: 'entryClear', remaining: 2});
  }

  advanceRoad(seconds) {
    const demo = this.ambulance;
    if (demo?.stage === 'priority' && !demo.car && demo.distance <= 100 + 1e-8) {
      demo.car = this.road.insertAmbulance();
    }
    this.road.advance(seconds, this.cycle.rates, this.signals, Boolean(demo && demo.stage !== 'approaching'));
  }

  advanceSecond() {
    const demo = this.ambulance;
    const signals = this.signals;
    this.time += 1000;
    if (demo && demo.stage !== 'approaching') {
      if (demo.stage === 'priority') {
        if (demo.car?.p >= this.scene.vehicle.AMBULANCE_CLEAR_POSITION) {
          Object.assign(demo, {stage: 'exitYellow', leaving: 0, remaining: yellow});
        } else if (!demo.car) demo.distance -= replaySpeed;
        return;
      }
      if (demo.stage.startsWith('entry')) demo.distance = Math.max(0, demo.distance - replaySpeed);
      if (--demo.remaining === 0) {
        if (demo.stage === 'entryYellow') Object.assign(demo, {stage: 'entryClear', remaining: 2});
        else if (demo.stage === 'entryClear') demo.stage = 'priority';
        else if (demo.stage === 'exitYellow') Object.assign(demo, {stage: 'exitClear', remaining: 2});
        else {
          this.ambulance = null;
          this.status = 'Ambulance cleared · normal signals resumed';
          this.cycle = planCycle(this.history, this.time);
          this.beginCycle();
        }
      }
      return;
    }
    if (demo) {
      demo.distance -= replaySpeed;
      if (demo.distance <= demo.radius + 1e-8 && signals.some(s => s.color === 'yellow' && s.seconds === 1)) {
        Object.assign(demo, {stage: 'entryClear', remaining: 2});
        return;
      }
    }
    if (this.cycleElapsed >= this.cycle.duration) {
      this.cycle = this.nextPlan;
      this.beginCycle();
    } else if (!demo) {
      if (this.cycleElapsed < this.checkpoints.length) this.road.restore(this.checkpoints[this.cycleElapsed]);
      else this.checkpoints.push(this.road.checkpoint());
    }
    if (demo && demo.distance <= demo.radius + 1e-8) this.beginPreemption(this.normalSignals());
  }

  step(wallSeconds) {
    while (wallSeconds > 0) {
      const stage = this.ambulance?.stage;
      const clearing = stage?.startsWith('entry') || stage?.startsWith('exit');
      const clockRate = clearing ? 2 : stage ? 12 : 1;
      const toBoundary = (1 - this.fraction) / clockRate;
      const dt = Math.min(wallSeconds, toBoundary);
      this.advanceRoad(dt * (clearing ? 2 : 1));
      if (wallSeconds < toBoundary) {
        this.fraction += dt * clockRate;
        break;
      }
      this.fraction = 0;
      wallSeconds -= dt;
      this.advanceSecond();
    }
  }

  seek(target) {
    if (this.ambulance) return;
    target = Math.max(0, Math.min(this.cycle.duration - 1, target));
    const saved = Math.min(target, this.checkpoints.length - 1);
    this.road.restore(this.checkpoints[saved]);
    this.time = this.cycle.timestamp + saved * 1000;
    this.fraction = 0;
    this.status = '';
    while (this.cycleElapsed < target) {
      this.advanceRoad(1);
      this.advanceSecond();
    }
  }

  nextCycle() {
    if (this.ambulance) return;
    const end = this.cycle.timestamp + this.cycle.duration * 1000;
    this.status = '';
    this.advanceRoad(1 - this.fraction);
    this.fraction = 0;
    this.advanceSecond();
    while (this.time < end) {
      this.advanceRoad(1);
      this.advanceSecond();
    }
  }
}
