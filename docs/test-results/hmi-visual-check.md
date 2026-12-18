# HMI visual verification — 18 December 2026

Application: hmi.py --seed 42, run using the project's Python 3.14.5 interpreter.

## Automated checks

All 23 tests passed: 14 backend and 9 real-Tk integration test methods.
See hmi-tests.txt. Initial test assertion failures and their correction are
preserved in hmi-initial-tests.txt and docs/ai-exchanges.md.

## Observed desktop checks

- Idle view displayed zero counters, disabled Stop/jam controls, and enabled Start.
- Clicked Start: status changed to Running and stage highlighting advanced.
- Observed counters reaching 5 completed and 2 rejected, current mouse 8,
  simulated quality readings, and production-log events.
- Clicked Simulate conveyor jam: red FAULT: Conveyor jam message appeared,
  the next stage turned red, and the log displayed Conveyor jam as its reason.
- Two successive fault snapshots held the same counts: 6 completed, 2 rejected,
  current mouse 9, next stage 4. Start and Stop were disabled.
- Clicked Reset fault: status became Stopped, preserving those counts, mouse 9
  and next stage 4. Reset did not automatically restart the line.
- Clicked Start: production resumed. Mouse 9 completed; the completed count
  reached 7 while rejected remained 2.
- Clicked Stop: status became Stopped, with mouse 10 paused before stage 6.
  The application was left open in that stopped state for the user to review.
- Window content was readable at its initial size. The log has scrollbars;
  its visible row count depends on available window height.

These are observations from one seeded simulation session, not factory results.
No screenshots are claimed as saved by this verification note. Rejection-reason
rendering is checked deterministically by test_rejection_reason_visible.
The HMI remains session-only; InfluxDB and Grafana are not connected yet.
