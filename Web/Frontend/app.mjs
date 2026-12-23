import {destination, directions, readHistory, Simulator, zoneNames} from '../Backend/simulation.mjs';
import {coordinates} from '../Backend/road.mjs';

const $ = id => document.getElementById(id);
const canvas = $('map');
const ctx = canvas.getContext('2d');
const colors = ['#ffda8b', '#8bd9ff', '#c4b4ff', '#99e7bc'];
const signalColors = {red: '#ff777d', yellow: '#ffd05c', green: '#5df0aa'};
const arrows = ['↑', '→', '↓', '←'];
const dayFormat = new Intl.DateTimeFormat('en-GB', {weekday: 'short', day: '2-digit', month: 'short', timeZone: 'UTC'});
const dateFormat = new Intl.DateTimeFormat('en-GB', {weekday: 'long', day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC'});
let history, scene, simulation, base, overlay, dynamic, scale;
let running = false;
let scrubbing = false;
let lastFrame = 0;
let displayKey = '';
let activeSetup = '';

function smoothPath(target, points) {
  const pairs = points.filter((_, i) => i % 2 === 0).map((x, i) => [x, points[i * 2 + 1]]);
  const last = pairs.at(-1);
  const first = pairs[0];
  if (last[0] === first[0] && last[1] === first[1]) pairs.pop();
  const preceding = pairs.at(-1);
  target.moveTo((first[0] + preceding[0]) / 2, (first[1] + preceding[1]) / 2);
  pairs.forEach(([x,y], i) => {
    const [nx,ny] = pairs[(i + 1) % pairs.length];
    target.quadraticCurveTo(x, y, (x + nx) / 2, (y + ny) / 2);
  });
}

function drawShape(target, shape, overrides = {}) {
  const {kind, points, smooth, width, dash, arrow, anchor, font} = shape;
  const fill = overrides.fill ?? shape.fill;
  const outline = overrides.outline ?? shape.outline;
  const [x,y,xx,yy] = points;
  if (kind === 'text') {
    const match = font?.match(/^(?:\{([^}]+)\}|(\S+))\s+(-?\d+)(.*)$/);
    const family = match?.[1] ?? match?.[2] ?? 'Segoe UI';
    const size = Math.abs(Number(match?.[3] ?? 12));
    const weight = match?.[4].includes('bold') ? 700 : 400;
    target.font = `${weight} ${size}px "${family}", "Segoe UI", sans-serif`;
    target.textAlign = anchor === 'w' ? 'left' : 'center';
    target.textBaseline = 'middle';
    target.fillStyle = fill || '#eff4ff';
    target.fillText(overrides.text ?? shape.text ?? '', x, y);
    return;
  }
  target.beginPath();
  if (kind === 'rectangle') target.rect(x, y, xx - x, yy - y);
  else if (kind === 'oval') target.ellipse((x + xx) / 2, (y + yy) / 2, (xx - x) / 2, (yy - y) / 2, 0, 0, Math.PI * 2);
  else if (smooth && kind === 'polygon') smoothPath(target, points);
  else {
    target.moveTo(x, y);
    for (let i = 2; i < points.length; i += 2) target.lineTo(points[i], points[i + 1]);
  }
  if (kind === 'polygon') target.closePath();
  if (fill && kind !== 'line') {
    target.fillStyle = fill;
    target.fill();
  }
  const stroke = kind === 'line' ? fill : outline;
  if (stroke) {
    target.strokeStyle = stroke;
    target.lineWidth = width || 1;
    target.lineCap = shape.capstyle || 'butt';
    target.lineJoin = shape.joinstyle || 'miter';
    target.setLineDash(dash ? dash.split(/\s+/).map(Number) : []);
    target.stroke();
    target.setLineDash([]);
  }
  if (arrow === 'last' && fill) {
    const [a,b,x2,y2] = points.slice(-4);
    const angle = Math.atan2(y2 - b, x2 - a);
    const dx = Math.cos(angle), dy = Math.sin(angle);
    target.beginPath();
    target.moveTo(x2 + 1.3 * dx, y2 + 1.3 * dy);
    target.lineTo(x2 - 5 * dx + 2.6 * dy, y2 - 5 * dy - 2.6 * dx);
    target.lineTo(x2 - 5 * dx - 2.6 * dy, y2 - 5 * dy + 2.6 * dx);
    target.fillStyle = fill;
    target.fill();
  }
}

function cacheLayer(shapes) {
  const layer = document.createElement('canvas');
  layer.width = canvas.width;
  layer.height = canvas.height;
  const painter = layer.getContext('2d');
  painter.scale(scale, scale);
  shapes.forEach(shape => drawShape(painter, shape));
  return layer;
}

function fitCanvas() {
  if (!scene) return;
  const wanted = Math.max(820, Math.round(canvas.clientWidth * Math.min(devicePixelRatio, 2)));
  if (wanted === canvas.width && base) return;
  scale = wanted / 820;
  canvas.width = wanted;
  canvas.height = Math.round(420 * scale);
  base = cacheLayer(scene.shapes.filter(shape => !shape.overlay &&
    (!shape.key || !shape.key.startsWith('zone_title') && !shape.key.startsWith('zone_counts'))));
  overlay = cacheLayer(scene.shapes.filter(shape => shape.overlay && !shape.key));
  dynamic = scene.shapes.filter(shape => shape.key);
  paint();
}

function drawVehicles() {
  simulation.road.approaches.forEach(({lanes}, origin) => lanes.forEach(({cars}, lane) => {
    const path = scene.lanes[origin][lane];
    for (const car of cars) {
      const [x,y] = coordinates(path, car.p, car.movement, scene.vehicle.SLIP_RADIUS);
      if (x < -12 || y < -12 || x > 832 || y > 432) continue;
      const [nx,ny] = coordinates(path, car.p + 1, car.movement, scene.vehicle.SLIP_RADIUS);
      ctx.save();
      ctx.translate(x, y);
      ctx.rotate(Math.atan2(ny - y, nx - x));
      ctx.fillStyle = car.emergency ? '#f8fafc' : colors[destination(origin, car.movement)];
      ctx.strokeStyle = car.emergency ? '#a52b43' : '#142b3b';
      ctx.lineWidth = car.emergency ? 2 : 1;
      const length = car.emergency ? 9 : 7;
      const width = car.emergency ? 5 : 4;
      ctx.fillRect(-length, -width, length * 2, width * 2);
      ctx.strokeRect(-length, -width, length * 2, width * 2);
      if (car.emergency) {
        ctx.fillStyle = '#a52b43';
        ctx.fillRect(-4, -1, 8, 2);
        ctx.fillRect(-1, -4, 2, 8);
      }
      ctx.restore();
    }
  }));
}

function totals(cycle) {
  const inbound = [0,0,0,0];
  const outbound = cycle.rates.map((rates, origin) => rates.reduce((sum, rate, movement) => {
    inbound[destination(origin, movement)] += rate;
    return sum + rate;
  }, 0));
  return [inbound, outbound];
}

function zoneName(i, context) {
  return i === 1 && ['Office arrival rush', 'Office departure rush'].includes(context) ? 'Office District' : zoneNames[i];
}

function paintMap(signals, inbound, outbound) {
  if (!base) return;
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  ctx.drawImage(base, 0, 0);
  if (!simulation) return;
  ctx.setTransform(scale, 0, 0, scale, 0, 0);
  const busiest = Math.max(...inbound);
  dynamic.filter(shape => !shape.overlay).forEach(shape => {
    const i = directions.findIndex(dir => shape.key.endsWith('_' + dir.toLowerCase()));
    if (shape.key.startsWith('zone_counts')) {
      drawShape(ctx, shape, {text: `To ${inbound[i].toFixed(1)}  ·  From ${outbound[i].toFixed(1)}`});
    } else if (shape.key.startsWith('zone_title')) {
      drawShape(ctx, shape, {text: `${arrows[i]} ${zoneName(i, simulation.cycle.context)}`});
    } else if (inbound[i] === busiest && busiest > 0) {
      drawShape(ctx, shape, {fill: '', outline: colors[i]});
    }
  });
  drawVehicles();
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  ctx.drawImage(overlay, 0, 0);
  ctx.setTransform(scale, 0, 0, scale, 0, 0);
  dynamic.filter(shape => shape.overlay).forEach(shape => {
    const [direction, kind] = shape.key.split('_');
    const signal = signals[directions.findIndex(dir => dir.toLowerCase() === direction)];
    if (kind === 'countdown') drawShape(ctx, shape, {text: String(signal.seconds ?? ''), fill: signalColors[signal.color]});
    else drawShape(ctx, shape, {fill: kind === signal.color ? signalColors[kind] : shape.fill});
  });
}

function explanation(inbound, outbound) {
  const demo = simulation.ambulance;
  const cycle = simulation.cycle;
  if (demo?.stage.startsWith('exit')) return 'Ambulance clear · restoring normal signals';
  if (demo?.car) return demo.car.p > 0 ? 'Ambulance crossing · north green held' : 'Ambulance in north lane · green held';
  if (demo) {
    const action = demo.stage === 'approaching' ? 'Ambulance approaching' : demo.stage === 'priority' ? 'North green held' : 'Clearing the intersection';
    return `${action} · ${Math.round(demo.distance)} m north · ETA ${Math.ceil(demo.distance / (60 / 3.6))} s`;
  }
  if (simulation.status) return simulation.status;
  const demand = cycle.rates.map(([,straight,right]) => straight + right);
  const peak = Math.max(...demand);
  if (!peak) return 'Each approach gets 15 seconds of green at minimum signal demand.';
  const leaders = directions.filter((_, i) => demand[i] === peak).map(dir => dir.toLowerCase());
  const actor = leaders.length === 1 ? `The ${leaders[0]} approach gets` : `The ${leaders.join(' and ')} approaches each get`;
  const total = inbound.reduce((a,b) => a + b);
  const concentration = [inbound, outbound].find(values => Math.max(...values) > total / 2);
  let prefix = '';
  if (concentration) {
    const index = concentration.indexOf(Math.max(...concentration));
    prefix = `${Math.round(concentration[index] / total * 100)}% of trips ${concentration === inbound ? 'head to' : 'leave'} the ${zoneName(index,cycle.context)}. `;
  }
  return `${prefix}${actor} ${Math.max(...cycle.phases.map(p => p.green))} s of green for ${peak.toFixed(1)} signal-controlled cars/min.`;
}

function paint() {
  if (!simulation) { paintMap(); return; }
  const signals = simulation.signals;
  const [incoming, outgoing] = totals(simulation.cycle);
  paintMap(signals, incoming, outgoing);
  const cycle = simulation.cycle;
  const demo = simulation.ambulance;
  const elapsed = simulation.cycleElapsed;
  const reason = explanation(incoming, outgoing);
  const key = [simulation.time, cycle.timestamp, reason, demo?.stage, running, activeSetup].join('|');
  if (key === displayKey) return;
  displayKey = key;
  const time = new Date(simulation.time);
  const clock = time.toISOString().slice(11,19);
  $('clock').textContent = `${dayFormat.format(time)} ${clock}`;
  $('clock').dateTime = time.toISOString().slice(0,19);
  const heading = demo ? 'Ambulance GPS replay' : cycle.context;
  if ($('context').textContent !== heading) $('context').textContent = heading;
  if ($('reason').textContent !== reason) $('reason').textContent = reason;
  $('cycle-start').textContent = `Started ${new Date(cycle.timestamp).toISOString().slice(11,19)}`;
  $('progress').textContent = demo ? 'GPS replay' : `${elapsed} / ${cycle.duration} s`;
  $('timeline').dataset.demo = String(Boolean(demo));
  $('seek').max = cycle.duration - 1;
  $('seek').value = elapsed;
  $('seek').setAttribute('aria-valuetext', `${elapsed} of ${cycle.duration} seconds`);
  $('fill').style.height = `${100 * elapsed / Math.max(1, cycle.duration - 1)}%`;
  directions.forEach((dir, index) => {
    const marker = $('markers').children[index];
    const {color, seconds} = signals[index];
    marker.style.bottom = `${100 * cycle.phases[index].start / (cycle.duration - 1)}%`;
    marker.classList.toggle('active', color !== 'red');
    marker.setAttribute('aria-label', `${dir} ${color}${seconds === null ? '' : `, ${seconds} seconds`}. Jump to ${dir} green.`);
    marker.disabled = !running || Boolean(demo);
  });
  $('seek').disabled = !running || Boolean(demo);
  $('next').disabled = !running || Boolean(demo);
  $('radius').disabled = Boolean(demo);
  $('ambulance').disabled = Boolean(demo);
  $('ambulance').textContent = demo ? 'Demo running' : 'Ambulance demo';
}

function frame(now) {
  if (simulation && running && !scrubbing && lastFrame && !document.hidden) {
    simulation.step(Math.min((now - lastFrame) / 1000, .1));
    paint();
  }
  lastFrame = now;
  requestAnimationFrame(frame);
}

function setupValue() { return `${$('date').value}T${$('time').value}`; }

function updateStart() {
  $('start').disabled = !history || setupValue() === activeSetup;
  $('start').textContent = !running ? 'Start' : $('start').disabled ? 'Running' : 'Reset';
}

function preview() {
  if (!history || !$('setup').checkValidity()) return false;
  simulation = new Simulator(history, Date.parse(setupValue() + ':00Z'), scene);
  displayKey = '';
  paint();
  return true;
}

function start() {
  if (!$('setup').reportValidity() || !preview()) return false;
  activeSetup = setupValue();
  running = true;
  updateStart();
  lastFrame = performance.now();
  paint();
  return true;
}

function seek(value) {
  if (!running || simulation.ambulance) return;
  simulation.seek(Number(value));
  paint();
}

$('setup').addEventListener('submit', event => { event.preventDefault(); start(); });
$('setup').addEventListener('input', () => {
  updateStart();
  if (!running) preview();
});
$('next').addEventListener('click', () => {
  simulation.nextCycle();
  lastFrame = performance.now();
  paint();
});
$('ambulance').addEventListener('click', () => {
  if (!running && !start()) return;
  simulation.startAmbulance(Number($('radius').value));
  paint();
});
$('seek').addEventListener('pointerdown', () => { scrubbing = true; });
for (const event of ['pointerup', 'pointercancel']) window.addEventListener(event, () => {
  if (scrubbing) lastFrame = performance.now();
  scrubbing = false;
});
$('seek').addEventListener('input', event => seek(event.target.value));

const main = $('simulator');
function setPresent(active) {
  main.classList.toggle('presenting', active);
  $('present').setAttribute('aria-pressed', String(active));
  $('present').textContent = active ? 'Exit  Esc' : 'Present  F11';
}

function present() {
  if (main.classList.contains('presenting')) {
    if (document.fullscreenElement) document.exitFullscreen().catch(() => setPresent(false));
    else setPresent(false);
    return;
  }
  if (!running && !start()) return;
  setPresent(true);
  main.requestFullscreen?.().catch(() => {});
}

$('present').addEventListener('click', present);
document.addEventListener('fullscreenchange', () => setPresent(Boolean(document.fullscreenElement)));
document.addEventListener('keydown', event => {
  if (event.key === 'F11') { event.preventDefault(); present(); }
  if (event.key === 'Escape' && main.classList.contains('presenting') && !document.fullscreenElement) setPresent(false);
});

for (const [index, dir] of directions.entries()) {
  const element = document.createElement('button');
  element.type = 'button';
  element.className = 'marker';
  element.textContent = dir;
  element.addEventListener('click', () => seek(simulation.cycle.phases[index].start));
  $('markers').append(element);
}
new ResizeObserver(fitCanvas).observe(canvas);

try {
  const [dataset, layout] = await Promise.all([
    fetch(new URL('../../Data/traffic_data.csv', import.meta.url)),
    fetch(new URL('../config/scene.json', import.meta.url)),
  ]);
  if (!dataset.ok || !layout.ok) throw new Error('Missing simulator files');
  history = readHistory(await dataset.text());
  scene = await layout.json();
  for (const date of history.dates) $('date').add(new Option(dateFormat.format(new Date(date + 'T00:00:00Z')), date));
  fitCanvas();
  preview();
  $('reason').textContent = 'Choose a date and time, then press Start.';
  updateStart();
  requestAnimationFrame(frame);
} catch (error) {
  $('reason').textContent = 'The simulator could not load. Open it from a web server and check that the CSV and web folder are available.';
  console.error(error);
}
