"""Real-database checks. --outage briefly stops ONLY this Compose project's DB."""
import argparse
import csv
from dataclasses import replace
import io
import json
from pathlib import Path
import subprocess
import time
import tkinter as tk

from database import DatabaseWriter, InfluxHTTP, Settings
from hmi import MouseHMI
from production import InspectionReadings, ProductionLine

PROJECT = Path(__file__).resolve().parent
RESULTS = PROJECT / "docs" / "test-results"


def wait_ready(client, timeout=40):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            if client.health():
                return
        except Exception:
            pass
        time.sleep(0.5)
    raise RuntimeError("InfluxDB did not become ready in time.")


def query_session(client, session, measurement, field):
    flux = (f'from(bucket: {json.dumps(client.settings.bucket)}) |> range(start: 0) '
            f'|> filter(fn: (r) => r.session == {json.dumps(session)} '
            f'and r._measurement == {json.dumps(measurement)} '
            f'and r._field == {json.dumps(field)})')
    result = client.query(flux)
    # Influx's annotated CSV repeats its header between tables; ignore both.
    rows = list(csv.reader(line for line in result.splitlines() if not line.startswith("#")))
    headers = None
    records = []
    for row in rows:
        if "_value" in row:
            headers = row
        elif row and headers and len(row) == len(headers):
            records.append(dict(zip(headers, row)))
    return result, records


def baseline(client):
    line = ProductionLine(seed=7, defect_probabilities=(0,) * 6)
    writer = DatabaseWriter(client)
    line.start()
    count = 0
    def store(event, jams=0):
        nonlocal count
        assert writer.submit(event, completed=line.completed, rejected=line.rejected, jam_count=jams)
        count += 1
    try:
        for stage in range(6):
            store(line.step(readings=InspectionReadings(5, 6, True)) if stage == 4 else line.step())
        line.defect_probabilities = (1, 0, 0, 0, 0, 0)
        store(line.step())
        line.defect_probabilities = (0,) * 6
        for _ in range(4):
            store(line.step())
        store(line.step(readings=InspectionReadings(4.5, 12, False)))
        store(line.step())
        store(line.simulate_conveyor_jam(), jams=1)
        assert writer.wait_idle(15), "Writes did not finish"
        status = writer.snapshot()
        assert status.written == count and status.failed == status.dropped == 0
        raw, events = query_session(client, writer.session, "mouse_production", "event_count")
        assert len(events) == count
        RESULTS.joinpath("influx-production-query.csv").write_text(raw, encoding="utf-8")
        _, reasons = query_session(client, writer.session, "mouse_production", "reason")
        reasons = [row["_value"] for row in reasons]
        assert "Housing damaged" in reasons
        assert "Conveyor jam" in reasons
        assert any("Button functional test failed" in reason for reason in reasons)
        raw, inspections = query_session(client, writer.session, "mouse_inspection", "usb_voltage")
        assert len(inspections) == 2
        RESULTS.joinpath("influx-inspection-query.csv").write_text(raw, encoding="utf-8")
        raw, faults = query_session(client, writer.session, "mouse_machine_events", "fault_count")
        assert len(faults) == 1
        RESULTS.joinpath("influx-fault-query.csv").write_text(raw, encoding="utf-8")
        return {"session": writer.session, "production_events": count,
                "inspections": len(inspections), "fault_events": len(faults),
                "completed": line.completed, "rejected": line.rejected,
                "rejection_reasons_verified": True}
    finally:
        writer.close()


def compose(*args):
    subprocess.run(["docker", "compose", *args], cwd=PROJECT, check=True,
                   stdout=subprocess.DEVNULL)


def outage(client, baseline_result):
    # Short probe timeout bounds the test's offline-drain duration. The normal
    # application's default remains one second per socket operation.
    probe_client = InfluxHTTP(replace(client.settings, timeout=0.25))
    writer = DatabaseWriter(probe_client, max_attempts=2, retry_delay=0.02)
    root = tk.Tk()
    root.withdraw()
    errors = []
    root.report_callback_exception = lambda *args: errors.append(str(args[1]))
    app = MouseHMI(root, ProductionLine(seed=42), interval_ms=80, database=writer)
    pulses = []
    try:
        compose("stop", "influxdb")
        app.start()
        root.after(300, lambda: pulses.append("responsive during outage"))
        root.after(850, app.stop)
        root.after(900, root.quit)
        root.mainloop()
        offline_events = len(app.log.get_children())
        assert offline_events >= 5 and pulses and not errors
        assert writer.wait_idle(30), "Offline probe queue did not drain before deadline"
        failed = writer.snapshot().failed
        assert failed > 0
        compose("start", "influxdb")
        wait_ready(client)
        _, preserved = query_session(client, baseline_result["session"], "mouse_production", "event_count")
        assert len(preserved) == baseline_result["production_events"]
        app.start()
        root.after(850, app.stop)
        root.after(900, root.quit)
        root.mainloop()
        assert writer.wait_idle(15)
        status = writer.snapshot()
        assert status.written > 0 and not errors
        raw, records = query_session(client, writer.session, "mouse_production", "event_count")
        assert len(records) == status.written
        RESULTS.joinpath("influx-recovery-query.csv").write_text(raw, encoding="utf-8")
        return {"offline_hmi_events": offline_events, "ui_heartbeat_observed": bool(pulses),
                "failed_writes": failed, "written_after_recovery": status.written,
                "persisted_baseline_events": len(preserved), "callback_errors": errors,
                "all_offline_events_recovered": False,
                "limitation": "Queue is memory-only; exhausted writes are not replayed."}
    finally:
        compose("start", "influxdb")
        app.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--outage", action="store_true", help="Stop/start this project's DB for verification")
    args = parser.parse_args()
    RESULTS.mkdir(parents=True, exist_ok=True)
    client = InfluxHTTP(Settings.from_env())
    wait_ready(client)
    result = {"baseline": baseline(client)}
    if args.outage:
        result["outage"] = outage(client, result["baseline"])
    result["result"] = "PASS"
    RESULTS.joinpath("influx-verification.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
