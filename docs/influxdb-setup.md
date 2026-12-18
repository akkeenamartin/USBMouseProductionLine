# InfluxDB integration

## Setup

Docker Desktop must be running. From this project's root:

```powershell
.\.venv\Scripts\python.exe init_env.py
docker compose up -d --wait influxdb
.\.venv\Scripts\python.exe hmi.py
```

init_env.py creates random local credentials in ignored .env, preserves existing values and appends missing Grafana settings. .env.example is a template, not working credentials. Operating
system environment variables override .env when loading the application.
The Python modules use the standard library, so requirements.txt has no packages.

Database address: http://localhost:8087. This Compose project has separate data
and configuration volumes and binds its port only to the local computer.
Do not change .env credentials after initialising a volume and expect Docker to
reset the stored account. InfluxDB setup variables apply to a new database.

Use `python hmi.py --no-database` (with the project's interpreter) for session-only
operation. Missing/invalid settings leave the interface usable with storage disabled.
The application reports write counts and failures below the production log.

## Stored data

All points have line and session tags. Each writer run has a new session UUID.
Mouse identifiers and cumulative counters restart with each application run;
use the session tag when interpreting totals. Timestamps are UTC microseconds.

| Measurement | Content |
|---|---|
| mouse_production | Every stage/fault event, result tag, mouse ID, stage, rejection/fault reason, cumulative completed/rejected/jam totals, rejection rate, event count and completion/rejection deltas |
| mouse_inspection | QC voltage, sensor response, button result, mouse ID and acceptance flag |
| mouse_machine_events | Conveyor fault reason and fault_count=1 |

Every event returns one queued write job; a job can contain multiple points.
The HMI's saved count is acknowledged event jobs, not number of individual fields
or points. Production control continues independently of storage.

## Example Flux query

```flux
from(bucket: "mouse-production")
  |> range(start: -1h)
  |> filter(fn: (r) => r._measurement == "mouse_inspection")
  |> filter(fn: (r) => r._field == "usb_voltage")
```

For time-range production totals, sum completed_delta or rejected_delta. Do not
sum cumulative totals; they repeat at each stage. Group across result tags when
calculating overall totals. Rejection rate excludes unfinished units.

## Failure and shutdown behaviour

- A single background thread performs HTTP writes; Tk callbacks never do network I/O.
- The in-memory queue is bounded at 500 event jobs. Full queues reject new jobs
  and increment the dropped counter.
- A write has a one-second socket timeout and up to three attempts with short
  exponential delays. Authentication and other non-transient errors are not retried.
- Retried jobs retain the same timestamps and tags. An acknowledged write is
  counted once. A failed request may nevertheless have reached the server; a
  failed count means unconfirmed, not guaranteed absent.
- Exhausted jobs are not replayed after recovery. The queue is not durable.
- Closing the HMI cancels timers and asks the worker to stop, waiting at most
  0.1 seconds. Pending/in-flight jobs may be discarded or unconfirmed.
- Close-time write flushing, exact delivery guarantees and a durable offline
  queue are outside this milestone.

## Verification

```powershell
.\.venv\Scripts\python.exe -m unittest -v
.\.venv\Scripts\python.exe verify_influx.py
# Optional controlled outage: stops/starts ONLY this Compose project's influxdb
.\.venv\Scripts\python.exe verify_influx.py --outage
```

The live check writes labelled verification sessions to the normal bucket and
queries them back. It saves results and CSV output under docs/test-results/. The outage
check also queries baseline data after restarting to verify volume persistence.
Automated HTTP stub tests are distinct from these real-server checks.

Stop this project's database when finished with `docker compose stop`.
Restart with `docker compose up -d --wait influxdb`. Named volumes retain data.

## API references

- https://docs.influxdata.com/influxdb/v2/write-data/developer-tools/api/
- https://docs.influxdata.com/influxdb/v2/query-data/execute-queries/influx-api/
- https://docs.influxdata.com/influxdb/v2/reference/syntax/line-protocol/
- https://docs.influxdata.com/influxdb/v2/install/use-docker-compose/

Grafana integration is implemented; see grafana-setup.md for the provisioned dashboard.
