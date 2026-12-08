# Traffic Signal Simulator

This Python desktop simulator uses 30 days of synthetic traffic records to assign green time at a four-way intersection.

## Launch

With Python 3.10 or newer and Tkinter installed, open a terminal in this folder and run `python app.py`. Choose a date, type a 24-hour time in `HH:MM` format, and click **Start**. If you need to regenerate the included dataset, run `python traffic_data.py`.

## Classroom demo

| Date | Time | What to point out |
| --- | --- | --- |
| Monday, 2 November 2026 | `06:45` | The west residential approach gets the most green during the morning commute. |
| Monday, 2 November 2026 | `07:45` or `14:30` | The north school approach gets the most green during weekday drop-off or pickup. |
| Monday, 2 November 2026 | `17:30` | The south highway approach gets the most green during the evening rush. It also carries the most traffic overnight. |
| Saturday, 7 November 2026 | `20:00` | The east commercial approach gets the most green during evening shopping. |

The explanation at the top describes the current cycle. Red digits count down to the next green. Green digits count down to yellow. Yellow lasts three seconds, and the yellow digits count down to red. The planned green durations stay fixed until all four approaches have completed their green and yellow phases.

Each blue dot is one simulated car. At Start, each approach gets one minute's worth of expected arrivals, rounded to whole cars. More cars arrive at the recorded rates and queue until green. North and south have three lanes each, and east and west have two each.
