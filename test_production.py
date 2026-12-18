"""Deterministic backend checks; run: python -m unittest -v."""

import unittest

from production import (
    DEFECT_REASONS, STAGES, InspectionReadings, LineState,
    ProductionLine, inspection_defects,
)

GOOD = InspectionReadings(5.0, 6.0, True)


class ProductionTests(unittest.TestCase):
    def make_line(self, probabilities=(0,) * 6):
        line = ProductionLine(seed=7, defect_probabilities=probabilities)
        line.start()
        return line

    def advance_to_qc(self, line):
        for _ in range(4):
            line.step()

    def finish_good_mouse(self, line):
        events = [line.step() for _ in range(4)]
        events.append(line.step(readings=GOOD))
        events.append(line.step())
        return events

    def test_idle_line_does_not_process(self):
        line = ProductionLine()
        self.assertIsNone(line.step())
        self.assertIsNone(line.simulate_conveyor_jam())
        self.assertEqual(line.total_started, 0)
        self.assertEqual(line.rejection_rate, 0)

    def test_complete_mouse_in_stage_order(self):
        line = self.make_line()
        events = self.finish_good_mouse(line)
        self.assertEqual([e.stage for e in events], list(STAGES))
        self.assertEqual([e.stage_number for e in events], list(range(1, 7)))
        self.assertEqual([e.result for e in events], ["Stage passed"] * 5 + ["Completed"])
        self.assertTrue(all(e.mouse_id == 1 for e in events))
        self.assertTrue(all(e.timestamp.utcoffset().total_seconds() == 0 for e in events))
        self.assertEqual((line.completed, line.rejected), (1, 0))
        self.assertEqual(events[4].readings, GOOD)
        self.assertEqual(line.step().mouse_id, 2)

    def test_specific_rejection_at_each_stage(self):
        for stage in range(6):
            with self.subTest(stage=stage):
                probabilities = [0] * 6
                probabilities[stage] = 1
                line = self.make_line(probabilities)
                for index in range(stage + 1):
                    event = line.step(readings=GOOD) if index == 4 else line.step()
                self.assertEqual(event.result, "Rejected")
                self.assertEqual(event.defect_reason, DEFECT_REASONS[stage])
                self.assertEqual((line.completed, line.rejected), (0, 1))
                self.assertEqual(line.rejection_rate, 100)
                self.assertEqual(line.step().mouse_id, 2)

    def test_qc_rejects_each_failed_criterion(self):
        samples = ((InspectionReadings(4.5, 6, True), "voltage"),
                   (InspectionReadings(5.5, 6, True), "voltage"),
                   (InspectionReadings(5, 11, True), "response"),
                   (InspectionReadings(5, 6, False), "Button"))
        for readings, reason in samples:
            with self.subTest(readings=readings):
                line = self.make_line()
                self.advance_to_qc(line)
                event = line.step(readings=readings)
                self.assertEqual(event.result, "Rejected")
                self.assertIn(reason, event.defect_reason)
                self.assertEqual(line.last_inspection, readings)
                self.assertEqual(line.completed, 0)

    def test_qc_records_multiple_failures(self):
        self.assertEqual(len(inspection_defects(InspectionReadings(4, 20, False))), 3)

    def test_inclusive_inspection_limits(self):
        for voltage in (4.75, 5.25):
            self.assertEqual(inspection_defects(InspectionReadings(voltage, 10, True)), ())

    def test_stop_and_start_preserve_current_unit(self):
        line = self.make_line()
        line.step()
        line.stop()
        self.assertIsNone(line.step())
        self.assertIsNone(line.simulate_conveyor_jam())
        self.assertEqual(line.current_stage_number, 2)
        line.start()
        event = line.step()
        self.assertEqual((event.mouse_id, event.stage_number), (1, 2))

    def test_jam_latches_until_reset_then_requires_start(self):
        line = self.make_line()
        self.finish_good_mouse(line)
        line.step()
        event = line.simulate_conveyor_jam()
        self.assertEqual((event.result, event.defect_reason), ("Fault", "Conveyor jam"))
        self.assertFalse(line.start())
        line.stop()
        self.assertEqual(line.state, LineState.FAULT)
        for _ in range(5):
            self.assertIsNone(line.step())
        self.assertIsNone(line.simulate_conveyor_jam())
        self.assertEqual((line.completed, line.rejected, line.total_started), (1, 0, 2))
        line.reset()
        self.assertEqual(line.state, LineState.STOPPED)
        self.assertEqual(line.fault_reason, "")
        self.assertIsNone(line.step())
        self.assertTrue(line.start())
        resumed = line.step()
        self.assertEqual((resumed.mouse_id, resumed.stage_number), (2, 2))

    def test_reset_does_not_clear_counts_or_repeat_passed_stage(self):
        line = self.make_line()
        self.finish_good_mouse(line)
        line.step()
        line.reset()
        line.start()
        self.assertEqual(line.completed, 1)
        self.assertEqual(line.step().stage_number, 2)

    def test_bad_configuration_rejected(self):
        for probabilities in ((0,), (0,) * 5 + (-1,), (0,) * 5 + (2,),
                              (0,) * 5 + (float("nan"),), (0,) * 5 + (True,)):
            with self.subTest(probabilities=probabilities):
                with self.assertRaises(ValueError):
                    ProductionLine(defect_probabilities=probabilities)

    def test_invalid_readings_rejected(self):
        for args in ((float("nan"), 6, True), (5, float("inf"), True),
                     (-1, 6, True), (5, -1, True), (5, 6, 1), ("5", 6, True)):
            with self.subTest(args=args):
                with self.assertRaises(ValueError):
                    InspectionReadings(*args)

    def test_misplaced_readings_do_not_change_state(self):
        line = self.make_line()
        with self.assertRaises(ValueError):
            line.step(readings=GOOD)
        self.assertEqual(line.total_started, 0)
        self.assertEqual(line.current_stage_number, 1)

    def test_same_seed_reproduces_results(self):
        first, second = ProductionLine(seed=42), ProductionLine(seed=42)
        first.start()
        second.start()
        for _ in range(200):
            a, b = first.step(), second.step()
            self.assertEqual((a.mouse_id, a.stage, a.result, a.defect_reason, a.readings),
                             (b.mouse_id, b.stage, b.result, b.defect_reason, b.readings))

    def test_long_run_counter_accounting(self):
        line = ProductionLine(seed=17)
        line.start()
        for _ in range(3000):
            line.step()
            active = int(line.current_mouse_id is not None)
            self.assertEqual(line.total_started, line.completed + line.rejected + active)
        self.assertGreater(line.completed, 0)
        self.assertGreater(line.rejected, 0)


if __name__ == "__main__":
    unittest.main()
