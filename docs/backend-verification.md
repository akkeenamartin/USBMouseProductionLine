# Backend verification — 18 December 2026

Environment: Python 3.14.5, standard library only.

## Run the backend demo

```powershell
.\.venv\Scripts\python.exe production.py
```

The fixed-seed demo processes five finished units: 4 completed and 1 rejected
(20.0% of finished units). These are demo results, not measured factory data.
The specific rejection is a sensor/circuit-board assembly defect on mouse 3.
Full output: test-results/backend-demo.txt.

## Run verification

```powershell
.\.venv\Scripts\python.exe -m unittest -v
```

Observed result: all 14 test methods passed. Several methods also check multiple
cases. Coverage includes stage sequence, rejection at each of six stages, each
inspection criterion, inclusive limits, invalid inputs, stopped/idle behaviour,
jam latching, reset/start recovery, seeded repeatability and counter accounting
across 3,000 stage steps. Full output: test-results/backend-tests.txt.

## Defined behaviour

- One call to step processes one stage; timing will be controlled by the HMI.
- Stop/Start pauses/resumes the current stage without losing the current unit.
- A conveyor jam is latched. Start cannot bypass it; Stop does not hide it.
- Reset clears the fault and leaves the line stopped. Start resumes the next
  unprocessed stage. Counts and completed stages are preserved.
- Rejected units leave the line immediately and are never counted as completed.
- Rejection rate uses completed plus rejected units, excluding work in progress.
- Events carry UTC timestamps, mouse IDs, stages, results and specific reasons.
- Quality inspection records voltage, sensor response time and button results.
- Events are returned to the caller; this backend does not persist them.

## Simulation assumptions

Passing quality readings: 4.75–5.25 V inclusive, sensor response from 0 to 10 ms
inclusive, and buttons_passed=True. These are chosen teaching assumptions, not
validated device specifications or standards. Multiple failures are retained.
Default per-stage defect probabilities are 2%, 2%, 2%, 2%, 1%, 1%, plus generated
quality failures. These probabilities are illustrative, not measured rates.

No HMI, database integration, Grafana dashboard or physical hardware has been
implemented or verified in this backend milestone.
