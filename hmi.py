"""Tkinter operator interface for the simulated USB mouse production line."""

import argparse
import tkinter as tk
from tkinter import ttk

from database import DatabaseWriter, InfluxHTTP, Settings
from production import LineState, ProductionLine, STAGES


class MouseHMI:
    STAGE_INTERVAL_MS = 800
    MAX_LOG_ROWS = 500

    def __init__(self, root, line=None, *, interval_ms=STAGE_INTERVAL_MS, database=None):
        if not isinstance(interval_ms, int) or isinstance(interval_ms, bool) or interval_ms < 1:
            raise ValueError("Stage interval must be a positive integer in milliseconds.")
        self.root = root
        self.line = line if line is not None else ProductionLine()
        self.interval_ms = interval_ms
        self._timer_id = None
        self._closed = False
        self.database = database
        self.jam_count = 0
        self._database_timer_id = None
        self.last_event = None
        root.title("USB Mouse Production Line — HMI")
        root.geometry("1120x810")
        root.minsize(960, 730)
        root.protocol("WM_DELETE_WINDOW", self.close)

        self.status = tk.StringVar(value="Idle — press Start")
        self.current_mouse = tk.StringVar(value="—")
        self.completed = tk.StringVar(value="0")
        self.rejected = tk.StringVar(value="0")
        self.rejection_rate = tk.StringVar(value="0.0%")
        self.next_stage = tk.StringVar(value="Next: 1. " + STAGES[0])
        self.latest_result = tk.StringVar(value="No production events yet.")
        self.voltage = tk.StringVar(value="—")
        self.response = tk.StringVar(value="—")
        self.buttons = tk.StringVar(value="—")
        self.database_status = tk.StringVar(value="Database disabled — session only")
        self._build_ui()
        self._refresh()
        self._poll_database()

    def _build_ui(self):
        style = ttk.Style(self.root)
        style.configure("Title.TLabel", font=("Segoe UI", 21, "bold"))
        style.configure("Metric.TLabel", font=("Segoe UI", 21, "bold"))
        style.configure("Status.TLabel", font=("Segoe UI", 12, "bold"))
        style.configure("Treeview", rowheight=27)

        content = ttk.Frame(self.root, padding=18)
        content.pack(fill="both", expand=True)
        content.columnconfigure(0, weight=1)
        content.rowconfigure(8, weight=1)
        ttk.Label(content, text="USB MOUSE PRODUCTION LINE", style="Title.TLabel").grid(
            row=0, column=0, sticky="w")
        ttk.Label(content, text="Software simulation • One mouse at a time • Inspection limits are teaching assumptions").grid(
            row=1, column=0, sticky="w", pady=(4, 14))

        controls = ttk.Frame(content)
        controls.grid(row=2, column=0, sticky="ew")
        self.start_button = ttk.Button(controls, text="Start", command=self.start)
        self.stop_button = ttk.Button(controls, text="Stop", command=self.stop)
        self.jam_button = ttk.Button(controls, text="Simulate conveyor jam", command=self.simulate_jam)
        self.reset_button = ttk.Button(controls, text="Reset fault", command=self.reset)
        for index, button in enumerate((self.start_button, self.stop_button, self.jam_button, self.reset_button)):
            button.grid(row=0, column=index, padx=(0, 8))
        self.status_label = ttk.Label(content, textvariable=self.status, style="Status.TLabel")
        self.status_label.grid(row=3, column=0, sticky="w", pady=(12, 12))

        metrics = ttk.Frame(content)
        metrics.grid(row=4, column=0, sticky="ew")
        for index, (title, variable) in enumerate((
                ("Current mouse", self.current_mouse), ("Completed mice", self.completed),
                ("Rejected mice", self.rejected), ("Rejection rate (finished units)", self.rejection_rate))):
            metrics.columnconfigure(index, weight=1, uniform="metrics")
            box = ttk.LabelFrame(metrics, text=title, padding=10)
            box.grid(row=0, column=index, sticky="ew", padx=(0, 8 if index < 3 else 0))
            ttk.Label(box, textvariable=variable, style="Metric.TLabel", anchor="center").pack(fill="x")

        stages = ttk.LabelFrame(content, text="Production stages", padding=10)
        stages.grid(row=5, column=0, sticky="ew", pady=(12, 0))
        self.stage_labels = []
        for index, stage in enumerate(STAGES):
            stages.columnconfigure(index % 3, weight=1, uniform="stage")
            label = tk.Label(stages, text=f"{index + 1}. {stage}", anchor="w", justify="left",
                             bg="#e7ebf0", fg="#172b4d", padx=10, pady=9,
                             wraplength=265, font=("Segoe UI", 10))
            label.grid(row=index // 3, column=index % 3, sticky="nsew", padx=3, pady=3)
            self.stage_labels.append(label)
        ttk.Label(stages, textvariable=self.next_stage).grid(row=2, column=0, columnspan=3, sticky="w", pady=(7, 0))

        inspection = ttk.LabelFrame(content, text="Latest quality inspection — simulated readings", padding=10)
        inspection.grid(row=6, column=0, sticky="ew", pady=(12, 0))
        for index, (title, variable) in enumerate((
                ("USB supply voltage", self.voltage), ("Sensor response", self.response),
                ("Button functional test", self.buttons))):
            inspection.columnconfigure(index, weight=1, uniform="inspection")
            box = ttk.Frame(inspection)
            box.grid(row=0, column=index, sticky="ew")
            ttk.Label(box, text=title).pack()
            ttk.Label(box, textvariable=variable, font=("Segoe UI", 17, "bold")).pack(pady=(4, 0))

        self.result_label = ttk.Label(content, textvariable=self.latest_result, wraplength=1000)
        self.result_label.grid(row=7, column=0, sticky="ew", pady=(12, 8))

        log_box = ttk.LabelFrame(content, text="Production log — UTC; latest 500 events (session only)", padding=8)
        log_box.grid(row=8, column=0, sticky="nsew")
        log_box.columnconfigure(0, weight=1)
        log_box.rowconfigure(0, weight=1)
        self.log = ttk.Treeview(log_box, columns=("time", "mouse", "stage", "result", "reason"),
                                show="headings", height=6)
        for name, title, width in (("time", "Time (UTC)", 85), ("mouse", "Mouse", 65),
                                  ("stage", "Stage", 270), ("result", "Result", 100),
                                  ("reason", "Defect / fault reason", 460)):
            self.log.heading(name, text=title)
            self.log.column(name, width=width, minwidth=60, stretch=name in ("stage", "reason"))
        self.log.grid(row=0, column=0, sticky="nsew")
        vertical = ttk.Scrollbar(log_box, orient="vertical", command=self.log.yview)
        vertical.grid(row=0, column=1, sticky="ns")
        horizontal = ttk.Scrollbar(log_box, orient="horizontal", command=self.log.xview)
        horizontal.grid(row=1, column=0, sticky="ew")
        self.log.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        self.log.tag_configure("Rejected", foreground="#b42318")
        self.log.tag_configure("Fault", foreground="#b42318")
        self.log.tag_configure("Completed", foreground="#16703c")
        ttk.Label(content, text="Reset clears the fault and preserves counts and unit progress. Press Start to resume.").grid(
            row=9, column=0, sticky="w", pady=(8, 0))
        ttk.Label(content, textvariable=self.database_status, wraplength=1000).grid(
            row=10, column=0, sticky="w", pady=(5, 0))

    def _poll_database(self):
        self._database_timer_id = None
        if self._closed:
            return
        if self.database is not None:
            status = self.database.snapshot()
            state = ("Warning" if status.last_error or status.failed or status.dropped
                     else "Ready" if status.written else "Waiting for first confirmed write")
            self.database_status.set(
                f"Database: {state} | saved {status.written} | pending {status.pending} | "
                f"failed {status.failed} | dropped {status.dropped}"
                + (f" | {status.last_error}" if status.last_error else ""))
            self._database_timer_id = self.root.after(500, self._poll_database)

    def _cancel_timer(self):
        if self._timer_id is not None:
            self.root.after_cancel(self._timer_id)
            self._timer_id = None

    def start(self):
        if self._closed or self.line.state == LineState.RUNNING:
            return
        if self.line.start():
            self._refresh()
            self._timer_id = self.root.after(self.interval_ms, self._tick)

    def stop(self):
        if self._closed:
            return
        self._cancel_timer()
        self.line.stop()
        self._refresh()

    def reset(self):
        if self._closed:
            return
        self._cancel_timer()
        self.line.reset()
        self._refresh()

    def simulate_jam(self):
        if self._closed:
            return
        event = self.line.simulate_conveyor_jam()
        if event is not None:
            self._cancel_timer()
            self._record(event)
            self._refresh()

    def _tick(self):
        self._timer_id = None
        if self._closed or self.line.state != LineState.RUNNING:
            return
        event = self.line.step()
        if event is not None:
            self._record(event)
        self._refresh()
        if self.line.state == LineState.RUNNING:
            self._timer_id = self.root.after(self.interval_ms, self._tick)

    def _record(self, event):
        self.last_event = event
        if event.result == "Fault":
            self.jam_count += 1
        if self.database is not None:
            self.database.submit(event, completed=self.line.completed,
                                 rejected=self.line.rejected, jam_count=self.jam_count)
        mouse = f"#{event.mouse_id}" if event.mouse_id is not None else "Machine"
        self.log.insert("", "end", values=(event.timestamp.strftime("%H:%M:%S"), mouse,
                        event.stage, event.result, event.defect_reason), tags=(event.result,))
        rows = self.log.get_children()
        if len(rows) > self.MAX_LOG_ROWS:
            self.log.delete(*rows[:len(rows) - self.MAX_LOG_ROWS])
        self.log.see(self.log.get_children()[-1])
        self.latest_result.set(f"Latest: {mouse} — {event.stage} — {event.result}"
                               + (f": {event.defect_reason}" if event.defect_reason else ""))
        self.result_label.configure(foreground="#b42318" if event.result in ("Rejected", "Fault") else "#172b4d")

    def _refresh(self):
        state = self.line.state
        faulted = state == LineState.FAULT
        running = state == LineState.RUNNING
        if faulted:
            self.status.set(f"FAULT: {self.line.fault_reason} — press Reset fault")
        else:
            self.status.set({LineState.IDLE: "Idle — press Start",
                             LineState.RUNNING: "Running",
                             LineState.STOPPED: "Stopped — press Start to resume"}[state])
        self.status_label.configure(foreground="#b42318" if faulted else "#16703c" if running else "#172b4d")
        self.start_button.configure(state="disabled" if running or faulted else "normal")
        self.stop_button.configure(state="normal" if running else "disabled")
        self.jam_button.configure(state="normal" if running else "disabled")
        self.reset_button.configure(state="disabled" if running else "normal")
        self.current_mouse.set(f"#{self.line.current_mouse_id}" if self.line.current_mouse_id else "—")
        self.completed.set(str(self.line.completed))
        self.rejected.set(str(self.line.rejected))
        self.rejection_rate.set(f"{self.line.rejection_rate:.1f}%")
        self.next_stage.set(f"Next: {self.line.current_stage_number}. {self.line.current_stage}")
        for index, label in enumerate(self.stage_labels):
            active = index + 1 == self.line.current_stage_number
            bg = "#b42318" if active and faulted else "#2459c4" if active and running else "#e7ebf0"
            label.configure(bg=bg, fg="white" if bg != "#e7ebf0" else "#172b4d")
        if self.line.last_inspection is not None:
            readings = self.line.last_inspection
            self.voltage.set(f"{readings.usb_voltage:.3f} V")
            self.response.set(f"{readings.sensor_response_ms:.2f} ms")
            self.buttons.set("PASS" if readings.buttons_passed else "FAIL")

    def close(self):
        if not self._closed:
            self._cancel_timer()
            if self._database_timer_id is not None:
                self.root.after_cancel(self._database_timer_id)
                self._database_timer_id = None
            if self.database is not None:
                self.database.close()
            self.line.stop()
            self._closed = True
            self.root.destroy()


def main():
    parser = argparse.ArgumentParser(description="USB mouse production HMI (simulated data)")
    parser.add_argument("--seed", type=int, default=None, help="Optional repeatable simulation seed")
    parser.add_argument("--no-database", action="store_true", help="Run without database storage")
    args = parser.parse_args()
    root = tk.Tk()
    database = None
    configuration_error = None
    if not args.no_database:
        try:
            database = DatabaseWriter(InfluxHTTP(Settings.from_env()))
        except ValueError:
            configuration_error = "Database disabled — check .env; run init_env.py for first setup"
    app = MouseHMI(root, ProductionLine(seed=args.seed), database=database)
    if configuration_error:
        app.database_status.set(configuration_error)
    root.mainloop()


if __name__ == "__main__":
    main()
