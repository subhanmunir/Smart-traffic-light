# Traffic Signal Simulator

This Python desktop simulator uses 30 days of synthetic traffic records to assign green time at a four-way intersection.

## Launch

With Python 3.10 or newer and Tkinter installed, open a terminal in this folder and run `python app.py`. Choose a date, type a 24-hour time in `HH:MM` format, and click **Start**. If you need to regenerate the included dataset, run `python traffic_data.py`.

## Classroom demo

| Date | Time | What to point out |
| --- | --- | --- |
| Monday, 2 November 2026 | `07:45` | School drop-off makes north the busiest approach. It gets **40 seconds** of green in the first cycle. |
| Saturday, 7 November 2026 | `20:00` | Market traffic makes south the busiest approach. It gets **36 seconds** of green in the first cycle. |

The explanation at the top describes the current cycle. Red digits count down to the next green. Green digits count down to yellow. Yellow lasts three seconds, and the yellow digits count down to red. The planned green durations stay fixed until all four approaches have completed their green and yellow phases.

Each blue dot is one simulated car. At Start, each approach gets one minute's worth of expected arrivals, rounded to whole cars. More cars arrive at the recorded rates and queue until green. North and south have three lanes each, and east and west have two each.
