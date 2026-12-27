# Code

All code targets the **Adafruit Metro M4 Express** connected to the TechRise **Payload Interface Board (PIB)**, which forwards World View balloon telemetry over UART (9600 baud, one 38-byte packet per second).

| Folder | File | What it is | Author |
|---|---|---|---|
| `flight/` | `WORLD33_code.py` | Our CircuitPython telemetry logger: reads balloon telemetry, detects flight-phase changes, and appends the latest packet to `/sd/WORLD.txt` on the microSD card about once per second. It doesn't read any gas or UV sensors (see below). | Team WORLD-33 |
| `flight/` | `worldview_lib.py` | Telemetry parser for the World View data stream. | Future Engineers starter library, **modified by Team WORLD-33** (see below) |
| `arduino-demo/` | `worldview.ino` | Arduino version of the telemetry demo, used while we were comparing Arduino with CircuitPython. | Future Engineers demo, **modified by Team WORLD-33** (GO LED blink logic) |
| `component-tests/` | `SDIO_code.py` | Test that writes "Hello World!" to the microSD breakout every 2 s, used to verify SD wiring before integrating it. | Adafruit example (MIT) |

## Sensor-reading code is not in this repository

`WORLD33_code.py` logs only balloon telemetry: time, position, altitude, speed, heading, vertical velocity, pressure and temperature. It never reads the ozone, CO₂, NO₂ or UV/light sensors, and neither does any other file here. The sensor columns in [`world33_flight_data.csv`](../results/data/world33_flight_data.csv) must therefore have come from code that is not in this repository.

## What we changed in the Future Engineers library

`worldview_lib.py` started as the Future Engineers TechRise starter library (written by Mark DeLoura and Arnie Martin). We added:

- **Status-color NeoPixel:** the on-board LED changes color with flight phase (initializing, launching, floating, terminating).
- **GO-LED blink codes,** so the payload's state can be read from outside the flight box:
  - PBF inserted, no data: slow blink (5 s)
  - PBF inserted, data streaming: medium blink (3 s)
  - PBF removed, no data: fast blink (1 s)
  - PBF removed, data streaming: solid on
- A public `prev_status` attribute so the main loop can log phase transitions.

These files are included for reference with attribution to Future Engineers. They are **not** covered by this repository's MIT license.

## Running it

1. Flash the Metro M4 Express with **CircuitPython 8.2.x**. We used 8.2.10, available from [circuitpython.org](https://circuitpython.org/board/metro_m4_express/).
2. Copy the required libraries (`neopixel.mpy`) from the CircuitPython library bundle into `CIRCUITPY/lib/`.
3. Copy `worldview_lib.py` to the board, and copy `WORLD33_code.py` to the board as `code.py`.
4. Connect the PIB, then stream data from the TechRise web simulator. A real flight provides the same stream.
5. Wiring: see [`../hardware/`](../hardware/). The SD card uses SPI with chip-select on **D10**.

Each logged line is CSV:

```
time, latitude, longitude, altitude_m, speed_mps, heading_deg, velocity_down_mps, pressure_pa, temperature_c
```

Flight-phase changes are written to the log as plain-text lines between data rows.

## Known issues

**`WORLD33_code.py` can log the same packet more than once.** In `worldview_lib.py`, the `new_data` flag is set when a data packet arrives and is cleared only when the `data` property is read. `WORLD33_code.py` checks `sim.new_data` but never reads `sim.data`, so after the first packet the flag stays true. The loop then writes a row on every pass, about once per second, whether or not a new packet has arrived. If telemetry stops for more than 1.5 s, the fields are written as `None`.

We found this by reading the code, not by testing it on hardware. The code is left unchanged as a record of the project.
