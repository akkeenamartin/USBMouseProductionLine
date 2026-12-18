"""Standalone USB mouse production simulation; uses only the Python standard library.

Inspection limits and defect probabilities are teaching assumptions, not product
specifications. Stop/start pauses/resumes a unit. Reset clears a fault and leaves
the line stopped, preserving the current unit, stage and production counters.
"""

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
import math
import random


STAGES = (
    "Prepare lower housing",
    "Install optical sensor and circuit board",
    "Install buttons and scroll wheel",
    "Connect and secure USB cable",
    "Close housing and perform quality inspection",
    "Package accepted mouse",
)
DEFECT_REASONS = (
    "Housing damaged",
    "Sensor or circuit board incorrectly fitted",
    "Button or scroll wheel mechanism faulty",
    "USB cable connection failed",
    "Housing closure failed",
    "Packaging incomplete",
)

# Simulation assumptions; bounds are inclusive.
VOLTAGE_MIN = 4.75
VOLTAGE_MAX = 5.25
RESPONSE_MAX_MS = 10.0
DEFAULT_DEFECT_PROBABILITIES = (0.02, 0.02, 0.02, 0.02, 0.01, 0.01)


class LineState(str, Enum):
    IDLE = "Idle"
    RUNNING = "Running"
    STOPPED = "Stopped"
    FAULT = "Fault"


@dataclass(frozen=True)
class InspectionReadings:
    usb_voltage: float
    sensor_response_ms: float
    buttons_passed: bool

    def __post_init__(self):
        for value in (self.usb_voltage, self.sensor_response_ms):
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError("Inspection readings must be finite numbers.")
            if not math.isfinite(value) or value < 0:
                raise ValueError("Inspection readings must be finite and non-negative.")
        if not isinstance(self.buttons_passed, bool):
            raise ValueError("buttons_passed must be True or False.")


def inspection_defects(readings: InspectionReadings) -> tuple[str, ...]:
    """Return all failed inspection criteria, retaining specific reasons."""
    reasons = []
    if not VOLTAGE_MIN <= readings.usb_voltage <= VOLTAGE_MAX:
        reasons.append("USB supply voltage outside simulated limits")
    if readings.sensor_response_ms > RESPONSE_MAX_MS:
        reasons.append("Optical sensor response too slow")
    if not readings.buttons_passed:
        reasons.append("Button functional test failed")
    return tuple(reasons)


@dataclass(frozen=True)
class ProductionEvent:
    timestamp: datetime
    mouse_id: int | None
    stage_number: int | None
    stage: str
    result: str
    defect_reason: str = ""
    readings: InspectionReadings | None = None


class ProductionLine:
    """Process at most one stage per step, ready for a future HMI timer.

    No sleeps, GUI calls or database operations occur here. A paused/faulted
    step returns None and does not consume random values or advance production.
    Events are returned to the caller for logging/storage, not retained forever.
    """

    def __init__(self, *, seed=None, defect_probabilities=DEFAULT_DEFECT_PROBABILITIES):
        probabilities = tuple(defect_probabilities)
        if len(probabilities) != len(STAGES):
            raise ValueError("Provide one defect probability per production stage.")
        for probability in probabilities:
            if (isinstance(probability, bool)
                    or not isinstance(probability, (int, float))
                    or not math.isfinite(probability)
                    or not 0 <= probability <= 1):
                raise ValueError("Defect probabilities must be numbers from 0 to 1.")
        self.defect_probabilities = probabilities
        self._random = random.Random(seed)
        self.state = LineState.IDLE
        self.fault_reason = ""
        self.completed = 0
        self.rejected = 0
        self.total_started = 0
        self.current_mouse_id = None
        self._stage_index = 0
        self.last_inspection = None

    @property
    def current_stage(self):
        """Next stage to process, including when a unit is paused or faulted."""
        return STAGES[self._stage_index]

    @property
    def current_stage_number(self):
        return self._stage_index + 1

    @property
    def rejection_rate(self):
        finished = self.completed + self.rejected
        return 100 * self.rejected / finished if finished else 0.0

    def start(self) -> bool:
        if self.state == LineState.FAULT:
            return False
        self.state = LineState.RUNNING
        return True

    def stop(self):
        # Stop must not hide a latched machine fault.
        if self.state != LineState.FAULT:
            self.state = LineState.STOPPED

    def reset(self):
        """Clear the fault; require Start before resuming the interrupted stage."""
        self.fault_reason = ""
        self.state = LineState.STOPPED

    def simulate_conveyor_jam(self) -> ProductionEvent | None:
        if self.state != LineState.RUNNING:
            return None
        self.fault_reason = "Conveyor jam"
        self.state = LineState.FAULT
        return ProductionEvent(
            datetime.now(timezone.utc), self.current_mouse_id,
            None, "Conveyor", "Fault", self.fault_reason,
        )

    def _generate_readings(self):
        return InspectionReadings(
            round(self._random.gauss(5.0, 0.12), 3),
            round(max(0.0, self._random.gauss(6.0, 2.0)), 2),
            self._random.random() >= 0.02,
        )

    def step(self, *, readings: InspectionReadings | None = None) -> ProductionEvent | None:
        """Process one stage; explicit QC readings allow repeatable verification.

        Readings may only be supplied at quality inspection. Invalid input is
        rejected before production state is changed.
        """
        if self.state != LineState.RUNNING:
            return None
        if readings is not None:
            if not isinstance(readings, InspectionReadings):
                raise TypeError("readings must be InspectionReadings.")
            if self._stage_index != 4:
                raise ValueError("Readings can only be supplied at quality inspection.")

        if self.current_mouse_id is None:
            self.total_started += 1
            self.current_mouse_id = self.total_started

        index = self._stage_index
        reasons = []
        if self._random.random() < self.defect_probabilities[index]:
            reasons.append(DEFECT_REASONS[index])
        if index == 4:
            readings = readings if readings is not None else self._generate_readings()
            self.last_inspection = readings
            reasons.extend(inspection_defects(readings))

        if reasons:
            result = "Rejected"
            self.rejected += 1
        elif index == len(STAGES) - 1:
            result = "Completed"
            self.completed += 1
        else:
            result = "Stage passed"

        event = ProductionEvent(
            datetime.now(timezone.utc), self.current_mouse_id, index + 1,
            STAGES[index], result, "; ".join(reasons), readings,
        )
        if result in ("Rejected", "Completed"):
            self.current_mouse_id = None
            self._stage_index = 0
        else:
            self._stage_index += 1
        return event


def demo():
    line = ProductionLine(seed=42)
    line.start()
    print("USB mouse production demo — all readings and defects are simulated.")
    while line.completed + line.rejected < 5:
        event = line.step()
        print(f"Mouse #{event.mouse_id} | {event.stage} | {event.result}"
              + (f" | {event.defect_reason}" if event.defect_reason else ""))
    line.stop()
    print(f"Completed: {line.completed}; rejected: {line.rejected}; "
          f"rejection rate: {line.rejection_rate:.1f}%")


if __name__ == "__main__":
    demo()
