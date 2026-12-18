# Grafana monitoring

## Start and open

From the USBMouseProductionLine folder, with Docker Desktop running:

```powershell
.\.venv\Scripts\python.exe init_env.py
docker compose up -d --wait
.\.venv\Scripts\python.exe hmi.py
```

Open http://localhost:3001/d/usb-mouse-production/usb-mouse-production-monitoring

The database remains on localhost:8087. This project's Grafana is on
localhost:3001, so it does not conflict with the desk-fan Grafana on port 3000.
Grafana 11.0.0 uses the existing course image available on this laptop; it is
explicitly versioned and is not described as the latest release.

The local dashboard permits anonymous read-only viewing. Administrator login
uses GRAFANA_ADMIN_USER and GRAFANA_ADMIN_PASSWORD from the ignored .env file.
init_env.py adds missing Grafana settings without replacing existing credentials.
Do not commit .env or copy its credentials to a public repository.

## Reproducible configuration

- docker-compose.yml: Grafana and InfluxDB services, local ports and separate volumes.
- grafana/provisioning/datasources/influxdb.yml: Flux datasource with stable UID
  usb-mouse-influx, connecting to http://influxdb:8086 on the Compose network.
- grafana/provisioning/dashboards/dashboard.yml: automatic dashboard loading.
- grafana/dashboards/usb-mouse.json: complete dashboard definition, with no token.
- grafana/build_dashboard.py: regenerates that JSON using the standard library.

Credentials are supplied through container environment variables, not embedded
in dashboard JSON. The datasource token is stored by Grafana as secure data.
To transfer the project, generate new local credentials and initialise new volumes.
Do not change .env passwords and expect accounts in existing volumes to reset.

The dashboard is provisioned as read-only. Edit the JSON or its generator and
wait for Grafana's provisioning refresh. Regenerate with:

```powershell
.\.venv\Scripts\python.exe grafana/build_dashboard.py
```

## Eight panels

1. Completed mice: sum of completed_delta in the selection.
2. Rejected mice: sum of rejected_delta in the selection.
3. Rejection rate: rejected / (completed + rejected), excluding unfinished units.
4. Conveyor jam count: sum of stored fault_count events.
5. USB supply voltage: mean simulated QC voltage per time window.
6. Optical sensor response: mean simulated response in milliseconds per window.
7. Button test pass rate: mean of PASS=100 and FAIL=0 per window.
8. Recent rejection and fault reasons: latest 10 matching events.

The default range is the last hour, with a five-second refresh. Run / session
selects a stored writer session. All includes all matching sessions, including
verification runs. Session options depend on the selected time range. No data
in a selection produces zero summary counts and 0% rejection rate; the latter
means no finished events, not measured perfect yield. Charts remain empty if no
inspection data exist. Source gaps are not filled with invented samples.

Totals count acknowledged/stored events in the selected time range and sessions.
They may differ from HMI counters, which are current-run totals, or when writes
failed during an outage. Cumulative snapshot totals are not summed. Each session
restarts its mouse IDs; select one session when interpreting specific mouse IDs.
Machine faults without an active unit use mouse ID 0.

## Actual verification — 18 December 2026

```powershell
.\.venv\Scripts\python.exe verify_grafana.py
```

The script creates a labelled fixture, fetches the provisioned dashboard and
executes all eight panel queries through Grafana's actual /api/ds/query endpoint.
It checks the datasource health, secure token configuration, exact provisioned
queries, empty summary selections and the session-dropdown query.

Observed fixture result: 2 completed, 1 rejected, 33.3333% rejection rate and
1 conveyor jam. Three QC inspections produced mean voltage 4.833333 V, response
8 ms and button pass rate 66.6667% within their aggregate window. The reasons
table returned the conveyor jam and the failed inspection's specific reasons.
All eight panel checks passed. Actual results and returned frames are saved as:

- docs/test-results/grafana-verification.json
- docs/test-results/grafana-query-results.json

Browser verification also selected that fixture session and displayed
2 / 1 / 33.3% / 1, plus the inspection charts and two rejection/fault rows.
Screenshots are genuine browser captures at the available narrow viewport:

- evidence/grafana-summary.jpg
- evidence/grafana-voltage-and-response.jpg
- evidence/grafana-inspection-and-reasons.jpg

The layout stacks panels at narrow widths. Some long table cells require
horizontal scrolling. A wider desktop browser displays the configured grid.
The screenshots show this labelled verification run, not physical manufacturing.

## References

- https://grafana.com/docs/grafana/latest/administration/provisioning/
- https://grafana.com/docs/grafana/latest/datasources/influxdb/configure/

Stop this project's services with `docker compose stop`; restart with
`docker compose up -d --wait`. Do not remove named volumes to stop services.
