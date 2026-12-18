# AI Assistance Record

This record preserves selected original prompts and responses, contributions,
corrections and verification results during development.

## Product planning

Date: 18 December 2026
Tool: ChatGPT/Codex

### Project and assistance
- Project student: Akkeenamma Martin
- A friend assisted with initial setup and product planning.
- AI assistance: ChatGPT/Codex

### Paraphrased prompt

> ok so first suggest a product for the project, follows the same guidelines that I have sent you

### Edited response excerpt

I’d suggest a **wired USB computer mouse production line**. It has a clear assembly process, measurable quality checks and useful fault scenarios.

The proposed six stages would be:

| Stage | Operation | Example rejection reason |
|---|---|---|
| 1 | Prepare the lower housing | Housing damaged |
| 2 | Install the optical sensor and circuit board | Sensor incorrectly fitted |
| 3 | Install buttons and scroll wheel | Button or wheel mechanism faulty |
| 4 | Connect and secure the USB cable | Cable connection failed |
| 5 | Close the housing and run quality inspection | Tracking or button test failed |
| 6 | Package accepted mice | Packaging incomplete |

The Python simulation could generate **sensor response time, USB supply voltage and button-test results**. Any acceptance thresholds would be documented as assumptions for the simulation.

The required features fit naturally:

- **HMI:** Start, Stop, Reset, current stage, completed/rejected counts and defect reasons.
- **Machine fault:** Simulated assembly-conveyor jam, displayed until reset.
- **InfluxDB:** Store production events, inspection readings and faults.
- **Grafana:** Plot sensor response time and voltage, alongside production totals and rejection rate.
- **Portfolio:** Explain the product, production sequence and software with screenshots.

A small SQLite maintenance log could be an optional extension. **AI is optional**; the core project already provides enough scope to demonstrate the required programming and monitoring work.

A suitable project name is **USB Mouse Production Line**, with repository name `USBMouseProductionLine`.

### Original selection response from the user

> ok lets go with the USB mouse production line, So guide me the first steps that I should do
> because we need evidence for AI usage right
> so we need to create necessary prompts as well

### Decision and AI contribution

Selected a wired USB mouse with six simulated production stages. The AI proposed the product, stage sequence, example rejection reasons, monitoring variables and possible software features. The assisting friend selected the concept in this exchange.

### Corrections and verification status

- No correction to the product suggestion has been recorded at this stage.
- The stages, rejection reasons and monitoring variables above are design proposals, not tested application behaviour.
- Inspection thresholds have not been implemented or validated.
- The screenshot of the initial setup shows commit 27a3fe6 containing README.md, .gitignore and this documentation file.
- Application implementation and functional verification have not started in the recorded work.
- Subsequent implementation, corrections and actual test results should be recorded as they occur.

## Backend implementation and verification — 18 December 2026

Tool: ChatGPT/Codex

### Original prompt

> ok so implement the backend in production.py and test it

### AI output summary (not a verbatim response)

The AI implemented production.py and test_production.py. The backend defines six
stages, simulated defect probabilities, quality readings, rejection reasons,
UTC events, counters and Start/Stop/Reset/jam controls. It includes a seeded
command-line demonstration. Tests use controlled inputs for repeatable checks.

### Code excerpt from the generated backend

```python
if not VOLTAGE_MIN <= readings.usb_voltage <= VOLTAGE_MAX:
    reasons.append("USB supply voltage outside simulated limits")
if readings.sensor_response_ms > RESPONSE_MAX_MS:
    reasons.append("Optical sensor response too slow")
if not readings.buttons_passed:
    reasons.append("Button functional test failed")
```

### Verification and limitations

The AI ran the tests using the project's Python 3.14.5 environment: all 14 test
methods passed. The seeded five-unit demonstration produced 4 completed and
1 rejected. Actual outputs are saved in docs/test-results/backend-tests.txt and
docs/test-results/backend-demo.txt. Detailed checks and assumptions are documented in
docs/backend-verification.md. No functional backend test failure was observed
in this implementation session. These checks do not establish GUI/database
behaviour or real-world product suitability. Human review remains to be done.

## Tkinter HMI implementation — 18 December 2026

Tool: ChatGPT/Codex

### Original prompt

> ok so lets implement the Tkinter HMI next and test it

### AI output summary (not a verbatim response)

The AI created hmi.py and test_hmi.py. The interface connects to the existing
backend using a Tk after callback, with Start, Stop, Reset fault and conveyor-jam
controls, stage indicators, counters, quality readings and a bounded session log.
No database or dashboard integration is included in this milestone.

### Generated code excerpt

```python
if event is not None:
    self._record(event)
self._refresh()
if self.line.state == LineState.RUNNING:
    self._timer_id = self.root.after(self.interval_ms, self._tick)
```

### Correction and verification

The initial test run had two assertion failures: Tk returned button-state values
as Tcl index objects, which the tests compared directly with Python strings.
The AI corrected the tests to use the ttk Button.instate method. This was a test
assertion correction, not evidence that the buttons had the wrong state.
The initial output is retained in docs/test-results/hmi-initial-tests.txt.

The corrected suite passed all 23 test methods: 14 backend and 9 HMI integration
checks using real Tk widgets, including a real after/mainloop check. Full output
is in docs/test-results/hmi-tests.txt. HMI checks cover completion, rejection reasons,
readings, stop/resume, fault/reset recovery, timer duplication, bounded logs and
safe window closure. Human review of the implementation remains necessary.

### Desktop control verification

The AI operated the visible HMI through Start, Simulate conveyor jam, Reset fault,
Start and Stop. A fault held mouse 9 at next stage 4 with counts 6 completed and
2 rejected. Reset preserved that state and left the line stopped; Start resumed
production and mouse 9 completed. The application was left stopped for review.
See docs/test-results/hmi-visual-check.md for observations and limits.

## InfluxDB integration — 18 December 2026

Tool: ChatGPT/Codex

### Original prompt

> ok so lets add the InfluxDB integration next and test it

### AI output summary (not a verbatim response)

The AI added a standard-library HTTP client for InfluxDB v2, explicit line
protocol encoding, bounded background writes, HMI database status, local
credential generation, a separate Docker Compose database on localhost:8087,
HTTP/queue/HMI tests and a reproducible real-database verification script.
The schema stores production events, inspection readings and conveyor faults
under separate measurements, with session tags and UTC timestamps.

### Generated code excerpt

```python
self.database.submit(event, completed=self.line.completed,
                     rejected=self.line.rejected, jam_count=self.jam_count)
```

The Tk callback submits a snapshot to a bounded queue. HTTP requests and bounded
retries happen on the worker thread, preserving HMI responsiveness.

### Corrections made during verification

- HTTP error handling initially produced resource warnings in tests because the
  HTTPError response had not been closed. The handler now closes it before
  raising a sanitised DatabaseError. The final full suite passed without those
  warnings.
- The first real outage probe did not drain its offline write queue within its
  15-second deadline. The probe now uses a shorter 0.25-second client timeout and
  a 30-second drain allowance. The ordinary application's one-second timeout
  was not changed. The repeated live outage test passed.
- The HMI shows Waiting for first confirmed write until an acknowledgement is
  received, avoiding a claim that the database is ready before the first write.

### Actual verification results

All 35 automated tests passed (backend, real Tk widgets, a local HTTP stub,
retry/exhaustion, authentication errors, bounded queue and slow-write UI checks).
Real InfluxDB read-back verified 14 production events, 2 inspection records and
1 conveyor fault. Baseline finished-unit counts were 1 completed and 2 rejected.
All 14 baseline production events survived a container stop/start.

During the real outage the HMI processed 9 events and executed its scheduled UI
heartbeat without callback errors. Nine offline write jobs exhausted their
attempts. After recovery nine new write jobs were confirmed and queried back.
Offline failed jobs were not replayed. This does not establish durable offline
recovery or guaranteed delivery. Pending writes can also be lost on HMI closure.

Evidence: docs/test-results/influx-integration-tests.txt, influx-verification.json,
influx-live-verification.txt and the influx-*-query.csv files.
API sources and operating instructions are in docs/influxdb-setup.md.
No code has been committed or pushed by the AI in this milestone.

## Grafana monitoring — 18 December 2026

Tool: ChatGPT/Codex

### Original prompt

> ok so lets add the Grafana monitoring next and test it

### AI output summary (not a verbatim response)

The AI added a separate Grafana service on localhost:3001, Flux datasource and
dashboard provisioning, an eight-panel dashboard JSON, a regeneration helper,
a session selector and a real Grafana API verification script. The initializer
adds missing Grafana settings without overwriting existing credentials.

### Generated query excerpt

```flux
  |> group(columns: ["_field"])
  |> aggregateWindow(every: v.windowPeriod, fn: mean, createEmpty: false)
  |> keep(columns: ["_time", "_value"])
```

Summary queries sum completion/rejection deltas, not repeated cumulative totals.
They use a zero-row fallback for empty selections. The rejection percentage is
calculated from stored finished events; charts aggregate actual stored QC data.

### Verification and limitations

All eight real panel queries passed through Grafana's datasource API. The
labelled fixture produced 2 completed, 1 rejected, 33.3333% rejection rate and
1 jam. Inspection aggregates were 4.833333 V, 8 ms and 66.6667% button pass rate.
The reasons table included the jam and specific inspection failures. Empty
summary selections returned zero. Datasource health, session options, secure
token configuration and provisioned-query equality were checked successfully.

Browser checks selected the fixture session and confirmed 2 / 1 / 33.3% / 1,
rendered charts and the two matching reason rows. Genuine screenshots, API
results are saved under docs/test-results/, screenshots under evidence/, and setup instructions under docs/.
No panel-query failures were observed in this milestone. An initial browser
selector click failed; the AI inspected the current page and used its labelled
session control successfully. This was an interaction issue, not a query failure.

The default All selection includes other stored runs and verification sessions.
Dashboard totals are time-range/session counts and can differ from HMI totals.
These are simulated data, and offline exhausted jobs remain unrecovered.
No commit or push was performed by the AI.
