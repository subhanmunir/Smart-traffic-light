# Smart Traffic Signal Simulator

An ICT project that simulates traffic at a four-way intersection. The Python desktop app uses 30 days of synthetic trip data to allocate green time, animate vehicles, and demonstrate how an ambulance can request priority at a traffic signal.

## Browser version

[Launch the simulator](https://subhanmunir.github.io/Smart-Flow/) on GitHub Pages. The browser version is hosted there and requires no installation.

The browser version reproduces the desktop map, signal heads, district cards, cycle slider, presentation mode, and ambulance demo. It uses the same CSV, timing rules, vehicle movement model, and seeded starting traffic. The site runs entirely in the browser with no backend, packages to install, or external requests.

To preview it locally, run this from the repository root:

```bash
python -m http.server 8000
```

Open [localhost:8000](http://localhost:8000).

### Publish on GitHub Pages

1. Push the project changes to the repository's default branch.
2. Open **Settings → Pages** and choose **GitHub Actions** as the publishing source.
3. Open **Actions → Publish browser simulator**, choose **Run workflow**, and select the default branch.
4. After the workflow succeeds, open the URL shown in the **github-pages** deployment to check the live site.

The workflow publishes the browser app and synthetic CSV. See the [GitHub Pages workflow guide](https://docs.github.com/en/pages/getting-started-with-github-pages/using-custom-workflows-with-github-pages).

To refresh the web map after changing the desktop drawing, run `python web/export_scene.py` on a computer with Tkinter. This regenerates the checked-in `web/scene.json`.

## Run the simulator

You need **Python 3.10 or newer** with **Tkinter** and a graphical desktop. No third-party Python packages are required. To check that Tkinter is available, run `python -m tkinter`. A small Tk window should open.

From a terminal in the repository folder, run:

```bash
python app.py
```

1. Choose a date and enter a time in 24-hour `HH:MM` format.
2. Click **Start**. Watch the signal countdowns, traffic queues, and district cards. Each vehicle's color indicates its destination. The district cards show estimated trips to and from each zone in cars per minute.
3. Drag the cycle slider to inspect a phase or click **Next cycle** to advance the simulation clock and traffic to the next cycle. Use **F11** to enter full screen and **Esc** to exit it.

### Scenarios to try

| Date | Time | What to watch |
| --- | --- | --- |
| Mon, 2 Nov 2026 | `07:45` | School drop-off sends many trips north. In the first cycle, south gets 40 seconds of green, while west gets 19 seconds because many west arrivals use the left-turn bypass. |
| Mon, 2 Nov 2026 | `09:30` | Office arrivals head east. Compare the busiest destination with the approach that gets the longest green. |
| Mon, 2 Nov 2026 | `16:35` | Office departures load the east approach as vehicles leave for homes and the highway. |
| Sat, 7 Nov 2026 | `01:00` | Overnight demand is light, with most traffic using the north–south corridor. |

## How the signal timing works

At the beginning of each cycle, the controller looks up average route counts for the current weekday and minute. For each approach, **signal demand** is the estimated number of straight and right-turn trips per minute. Left turns use a bypass and yield before merging.

The busiest approach sets the available extra green time. It gets **15 seconds** at zero demand, **30 seconds** at 10 cars/min, and **40 seconds** at 25 cars/min or more. Between these points, the controller scales the extra time linearly. Each approach then gets its share of the extra time based on its demand relative to the busiest approach:

```text
green_seconds = 15 + round(extra_seconds * approach_demand / busiest_demand)
```

If all four demands are zero, every approach receives 15 seconds of green. The normal phase order is **North → East → South → West**, with **3 seconds of yellow** after each green. Theoretical normal cycle bounds are **72–172 seconds**, depending on the sum of the four green durations. The controller recalculates timing at the start of the next cycle.

For example, at Monday 07:45, south has 27 signal-controlled arrivals per minute and receives the full 25 extra seconds. East has 18, so it gets `15 + round(25 × 18 / 27) = 32` seconds. Together, the four green durations are `17 + 32 + 40 + 19` seconds. With four yellow intervals, the cycle lasts **120 seconds**.

## Ambulance demo

Select **500 m** or **1000 m** under **Detection radius** and click **Ambulance demo**. The simulator replays GPS positions for an ambulance approaching from the north. The status shows the approach before the ambulance enters the visible lane.

1. When the ambulance enters the detection radius, the controller holds an existing north green or ends the active phase with yellow and an all-red interval before opening north.
2. The ambulance joins the center lane on the north approach and follows the vehicles ahead. North stays green until it passes the far side of the junction.
3. After it clears, north goes through yellow and all-red, and a fresh normal cycle begins.

The demo uses simulated positions and an illustrative **2-second all-red interval**. It is intended for classroom demonstration with synthetic traffic data.

## Dataset and project files

The included CSV has **43,200 records**, one per minute over 30 days. Each record stores the date, time, traffic scenario, four approach totals, and 12 origin-to-destination counts such as `west_to_north`. During simulation, the loader averages matching weekday and minute records. The controller uses those averages for timing, and the animation uses them to generate vehicle arrivals.

| File | Purpose |
| --- | --- |
| [`app.py`](app.py) | Tkinter interface, intersection drawing, playback controls, and simulation clock. |
| [`controller.py`](controller.py) | Green time allocation, signal states, countdowns, and ambulance preemption. |
| [`traffic_flow.py`](traffic_flow.py) | Vehicle arrivals, lane selection, acceleration, braking, queues, and merges. |
| [`traffic_data.py`](traffic_data.py) | Generates the dataset and loads average trip rates by weekday and minute. |
| [`traffic_data.csv`](traffic_data.csv) | Included synthetic traffic dataset. |
| [`ambulance_tracker.py`](ambulance_tracker.py) | Simulated ambulance position updates and detection radius. |

To regenerate the dataset, run `python traffic_data.py`. This replaces the included `traffic_data.csv`.

## Project members

- Syed Subhan Munir
- Fazal Abbas
