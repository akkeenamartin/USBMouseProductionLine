"""Integration checks using real Tk widgets and the real production backend."""

import tkinter as tk
import unittest

from hmi import MouseHMI
from production import InspectionReadings, LineState, ProductionLine


class PassingLine(ProductionLine):
    def _generate_readings(self):
        return InspectionReadings(5, 6, True)


class HMITests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.callback_errors = []
        self.root.report_callback_exception = lambda *args: self.callback_errors.append(args)
        self.line = PassingLine(seed=7, defect_probabilities=(0,) * 6)
        self.app = MouseHMI(self.root, self.line, interval_ms=10000)

    def tearDown(self):
        self.app.close()
        self.assertEqual(self.callback_errors, [])

    def tick_once(self):
        self.app._cancel_timer()
        self.app._tick()

    def test_initial_controls_and_values(self):
        self.assertFalse(self.app.start_button.instate(("disabled",)))
        self.assertTrue(self.app.stop_button.instate(("disabled",)))
        self.assertTrue(self.app.jam_button.instate(("disabled",)))
        self.assertEqual(self.app.completed.get(), "0")

    def test_completion_updates_log_counters_and_readings(self):
        self.app.start_button.invoke()
        for _ in range(6):
            self.tick_once()
        self.assertEqual(self.app.completed.get(), "1")
        self.assertEqual(self.app.rejected.get(), "0")
        self.assertEqual(self.app.voltage.get(), "5.000 V")
        self.assertEqual(self.app.response.get(), "6.00 ms")
        self.assertEqual(self.app.buttons.get(), "PASS")
        rows = self.app.log.get_children()
        self.assertEqual(len(rows), 6)
        self.assertEqual(self.app.log.item(rows[-1], "values")[3], "Completed")

    def test_rejection_reason_visible(self):
        self.line.defect_probabilities = (1, 0, 0, 0, 0, 0)
        self.app.start_button.invoke()
        self.tick_once()
        self.assertEqual(self.app.rejected.get(), "1")
        values = self.app.log.item(self.app.log.get_children()[-1], "values")
        self.assertEqual(values[3:], ("Rejected", "Housing damaged"))
        self.assertIn("Housing damaged", self.app.latest_result.get())
        self.assertEqual(self.app.rejection_rate.get(), "100.0%")

    def test_stop_cancels_timer_and_resume_keeps_unit(self):
        self.app.start_button.invoke()
        self.tick_once()
        self.app.stop_button.invoke()
        self.assertIsNone(self.app._timer_id)
        self.app._tick()
        self.assertEqual(len(self.app.log.get_children()), 1)
        self.app.start_button.invoke()
        self.tick_once()
        self.assertEqual((self.line.current_mouse_id, self.line.current_stage_number), (1, 3))

    def test_fault_display_latching_and_recovery(self):
        self.app.start_button.invoke()
        self.tick_once()
        self.app.jam_button.invoke()
        self.assertIn("FAULT: Conveyor jam", self.app.status.get())
        self.assertTrue(self.app.start_button.instate(("disabled",)))
        self.assertFalse(self.app.reset_button.instate(("disabled",)))
        self.assertIsNone(self.app._timer_id)
        rows = len(self.app.log.get_children())
        self.app.start_button.invoke()
        self.app._tick()
        self.assertEqual(len(self.app.log.get_children()), rows)
        self.app.reset_button.invoke()
        self.assertEqual(self.line.state, LineState.STOPPED)
        self.assertIsNone(self.app._timer_id)
        self.app.start_button.invoke()
        self.tick_once()
        self.assertEqual(self.app.last_event.stage_number, 2)
        self.assertEqual(self.app.last_event.mouse_id, 1)

    def test_repeated_start_keeps_single_timer(self):
        self.app.start()
        timer = self.app._timer_id
        for _ in range(5):
            self.app.start()
        self.assertEqual(self.app._timer_id, timer)

    def test_log_is_bounded_without_resetting_counts(self):
        self.app.MAX_LOG_ROWS = 5
        self.app.start()
        for _ in range(12):
            self.tick_once()
        self.assertEqual(len(self.app.log.get_children()), 5)
        self.assertEqual(self.line.completed, 2)

    def test_real_event_loop_advances_then_stops(self):
        self.app.interval_ms = 5
        self.app.start_button.invoke()
        self.root.after(150, self.app.stop)
        self.root.after(200, self.root.quit)
        self.root.mainloop()
        self.assertGreater(self.line.total_started, 0)
        self.assertGreater(len(self.app.log.get_children()), 0)
        self.assertEqual(self.line.state, LineState.STOPPED)
        self.assertIsNone(self.app._timer_id)

    def test_close_cancels_timer_and_is_idempotent(self):
        self.app.start()
        self.app.close()
        self.assertIsNone(self.app._timer_id)
        self.assertTrue(self.app._closed)
        self.app.close()
        self.app.start()


if __name__ == "__main__":
    unittest.main()
