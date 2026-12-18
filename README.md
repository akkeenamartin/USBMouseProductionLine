# USB Mouse Production Line

A Python simulation of a wired USB mouse manufacturing process.

## Planned stages
1. Prepare the lower housing.
2. Install the optical sensor and circuit board.
3. Install buttons and scroll wheel.
4. Connect and secure the USB cable.
5. Close the housing and perform quality inspection.
6. Package accepted units.

## Features and progress
- Implemented: production processing and specific rejection reasons
- Implemented: Tkinter HMI with Start, Stop, Reset and fault display
- Implemented: background InfluxDB storage of events, readings and faults
- Implemented: provisioned eight-panel Grafana dashboard and session filter

All manufacturing operations and inspection readings are simulated.
## Backend milestone

The standalone backend is implemented in `production.py` and uses only the
Python standard library. Run the demonstration and tests from the project root:

```powershell
.\.venv\Scripts\python.exe production.py
.\.venv\Scripts\python.exe -m unittest -v
```

See [backend verification](docs/backend-verification.md) for the actual results,
control behaviour and inspection assumptions. InfluxDB storage and Grafana monitoring are implemented.
## Tkinter HMI

```powershell
.\.venv\Scripts\python.exe hmi.py
```

Optional repeatable simulation: `python hmi.py --seed 42` (use the project's
virtual-environment interpreter). All displayed readings are simulated.

Start begins or resumes processing; Stop pauses the current unit. Simulate
conveyor jam latches a fault and stops processing. Reset fault clears it while
preserving counters and unit progress; press Start to resume. Reset does not
clear production totals. The visible log shows at most 500 events from this session. With database settings configured, events are also sent to InfluxDB. Closing clears the visible session; acknowledged database data remain stored. The highlighted stage is the next stage to process.

Run all backend and Tkinter integration checks:

```powershell
.\.venv\Scripts\python.exe -m unittest -v
```

Tkinter checks require a desktop with Tcl/Tk available. See
`docs/test-results/hmi-tests.txt` for the actual test output.
## InfluxDB setup and verification

See [InfluxDB setup](docs/influxdb-setup.md) for credentials, schema, queries,
verification commands and delivery limitations. The separate database uses
localhost:8087 and persistent Docker volumes.

```powershell
.\.venv\Scripts\python.exe init_env.py
docker compose up -d --wait influxdb
.\.venv\Scripts\python.exe hmi.py
```

Keep .env private. It is ignored by Git. To transfer the project, generate new
local credentials and initialise a new database on the destination computer.
## Grafana dashboard

Open http://localhost:3001/d/usb-mouse-production/usb-mouse-production-monitoring

```powershell
.\.venv\Scripts\python.exe init_env.py
docker compose up -d --wait
.\.venv\Scripts\python.exe verify_grafana.py
```

The eight-panel dashboard and datasource are automatically provisioned from
`grafana/`. Local viewing is read-only without login; administrator credentials
are in .env. See [Grafana setup and verification](docs/grafana-setup.md).
Choose a run/session and time range. All includes verification sessions;
dashboard totals may differ from the current HMI run.

## Evidence folders

- `evidence/`: screenshots only.
- `docs/test-results/`: test logs, query output and verification notes.
