# HMI screenshot capture — 18 December 2026

The three JPEGs in evidence/ are actual captures of the application's window.
No displayed readings, results or production counts were altered.

- hmi-normal-production.jpg: Running; 2 completed, 0 rejected; the latest log
  event is mouse 2 completing packaging. The current-unit dash is the interval
  between finishing that mouse and starting the next one.
- hmi-rejected-mouse.jpg: Stopped; 3 completed, 1 rejected. The log was scrolled
  to show mouse 3 rejected at sensor/circuit-board installation with the reason
  Sensor or circuit board incorrectly fitted. The latest inspection readings
  belong to the later inspected mouse, not mouse 3's assembly rejection.
- hmi-conveyor-jam.jpg: Fault latched during mouse 5, with 3 completed and
  1 rejected. The red status and production log both show Conveyor jam.

The captures show different moments in the same seeded simulation session;
they are not screenshots of physical manufacturing. The fault is reset after
capture and the line is left stopped, preserving counters and mouse progress.

The conveyor-jam image was replaced with a fresh cursor-free capture after a second jam demonstration on the same paused mouse 5. Both fault rows are genuine events; counts remain 3 completed and 1 rejected. No image content was edited.
