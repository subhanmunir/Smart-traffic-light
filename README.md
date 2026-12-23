# Smart Flow


[Run the live demo](https://subhanmunir.github.io/SmartFlow/Web/Frontend/) on GitHub Pages. No installation is required.


## Project overview


The simulator adjusts green light durations at a four-way intersection based on traffic demand. At the start of each cycle, it estimates how many vehicles will arrive from each direction using 30 days of simulated traffic data. Busier approaches get more green time, ranging from 15 to 40 seconds.


The ambulance demo shows how the signals respond to an emergency vehicle approaching from the north. The controller gives the ambulance priority and returns to the normal signal cycle once it clears the intersection.


## Technologies used


| Technology | Role |
| --- | --- |
| Python and Tkinter | Signal timing, vehicle movement and the desktop interface |
| HTML, CSS and JavaScript | Browser interface, simulation and animation |
| CSV | Stores 43,200 one-minute traffic records in [traffic_data.csv](Data/traffic_data.csv) |
| GitHub Pages | Hosts the browser version |


## Project structure


- `Desktop/Backend/`: Python traffic controller, vehicle movement, traffic data processing and ambulance tracking.
- `Desktop/FrontEnd/`: Tkinter desktop application.
- `Web/Frontend/`: browser interface and entry script.
- `Web/Backend/`: browser-side traffic and vehicle simulation logic.
- `Web/config/`: exported intersection scene.
- `Data/`: shared traffic CSV.
- `.github/workflows/`: GitHub Pages deployment workflow.


Both versions run locally on the user's device. The web version uses JavaScript in the browser and does not require a backend server.


## Setup and run instructions


### Browser


Open the [live demo](https://subhanmunir.github.io/SmartFlow/Web/Frontend/) in a web browser and follow the example below.


### Python desktop app


1. Install Python 3.10 or newer with Tkinter. No third-party packages are required.
2. Download the repository using **Code > Download ZIP** and extract it.
3. Open a terminal at the repository root and run the following command.


   ```bash
   python Desktop/FrontEnd/app.py
   ```


### Try a morning rush hour


1. Select **2 November 2026**, enter **07:45** and click **Start**.
2. Compare the green times in the first cycle. The south approach gets 40 seconds, while the west approach gets 19 seconds.
3. Click **Ambulance demo** and watch the north signal as the ambulance approaches and clears the intersection.


## Project members


- Syed Subhan Munir
- Fazal Abbas
