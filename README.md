# Traffic Signal Simulator

This Python desktop simulator uses 30 days of synthetic origin-to-destination trips to animate traffic and assign green time at a four-way intersection.

## Launch

With Python 3.10 or newer and Tkinter installed, open a terminal in this folder and run `python app.py`. Choose a date, type a 24-hour time in `HH:MM` format, and click **Start**. If you need to regenerate the included dataset, run `python traffic_data.py`.

## Classroom demo

| Date | Time | What to point out |
| --- | --- | --- |
| Monday, 2 November 2026 | `06:45` | Most trips leave the west residential area for work and the highway. |
| Monday, 2 November 2026 | `07:45` or `14:30` | Most trips head north toward the school. The north approach sends the fewest cars into the intersection. |
| Monday, 2 November 2026 | `09:30` | Office arrival rush. Most trips head east toward the offices, and the east approach sends the fewest cars. |
| Monday, 2 November 2026 | `16:35` | Office departure rush. Most trips leave the east office district for homes and the highway. |
| Monday, 2 November 2026 | `17:30` | Evening rush traffic heads south toward the highway. |
| Monday, 2 November 2026 | `18:40` | Evening trips bring drivers back to the west residential area. |
| Saturday, 7 November 2026 | `14:00` or `20:00` | Commercial rush. Most trips head east toward shops, and the east approach sends the fewest cars. The evening rush also runs on weekdays. |
| Saturday, 7 November 2026 | `01:00` | Traffic is light, with most of it passing along the north–south corridor. |

Each car uses its destination's color. The zone cards show estimated cars per minute going to and coming from each district. The outline marks the busiest destination. Trips that start and end on the same side stay outside the junction.

Each signal uses only its own through and right-turn demand to set green time. Red digits count down to green, green digits count down to yellow, and yellow digits count down to red. The planned timings stay fixed for the current cycle.

At Start, each approach gets about 20 seconds of initial traffic. New cars arrive at the recorded rates and keep their destination while waiting. Left turns take the bypass around the blue island, yield to through traffic, and leave a gap between consecutive merges. Right turns use the lane nearest the center line, and straight traffic can use any inbound lane.

Cars accelerate away from queues, brake as they approach stopped traffic, and slow for turns. **Next cycle** advances the simulation clock to the next cycle's start and carries the traffic through the remaining time in the current cycle.

The CSV contains four approach totals and twelve directional trip counts, such as `west_to_north`. Older files with approach totals still load. The simulator estimates their route mix from the time-of-day profiles.

## Ambulance demo

Choose **500 m** or **1000 m** under **Detection radius** and click **Ambulance demo**. The demo starts just outside the selected radius and detects the ambulance after two simulated seconds. It plays one GPS fix per simulated second for the approach at 60 km/h. The GPS approach plays at **12×**. On the map, the ambulance moves with the traffic and its crossing time depends on the queue. Clearance phases play at **2×**. For a comparison, start from the same date, time and cycle position before selecting the other radius.

At detection, the controller extends an existing north green or clears the previous phase with yellow and all-red before opening north. It holds north green until the replay confirms that the ambulance has cleared the junction. Bypass merges wait during preemption. The cycle slider and next-cycle button are available again when normal timing resumes.

This classroom demo uses a scripted position feed and an illustrative two-second all-red interval. The status shows the ambulance's GPS approach before it enters the visible map. It then joins the center lane on the north approach, follows the cars ahead, and keeps its green until it passes the far side of the junction.
