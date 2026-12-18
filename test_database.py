"""Storage checks with a local HTTP stub; real InfluxDB is checked separately."""
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import tempfile
from threading import Event, Thread
import time
import tkinter as tk
import unittest

from database import DatabaseError, DatabaseWriter, InfluxHTTP, Settings, encode_event, read_env
from hmi import MouseHMI
from production import InspectionReadings, ProductionEvent, ProductionLine


def sample_event(result="Stage passed", readings=None):
    return ProductionEvent(datetime.now(timezone.utc), 1, 5, "Inspection", result,
                           'Example "quoted" reason' if result == "Rejected" else "", readings)


class HTTPStub(BaseHTTPRequestHandler):
    def do_POST(self):
        self.server.requests.append((self.path, self.headers,
                                     self.rfile.read(int(self.headers["Content-Length"])).decode()))
        self.send_response(self.server.code)
        self.end_headers()
        self.wfile.write(b"response body must not enter error messages")

    def log_message(self, *args):
        pass


class HTTPTests(unittest.TestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), HTTPStub)
        self.server.code = 204
        self.server.requests = []
        self.thread = Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.client = InfluxHTTP(Settings(f"http://127.0.0.1:{self.server.server_port}", "test-token"))

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def test_write_uses_auth_and_explicit_microsecond_precision(self):
        self.client.write("measurement value=1i 123")
        path, headers, body = self.server.requests[-1]
        self.assertIn("/api/v2/write?", path)
        self.assertIn("precision=us", path)
        self.assertEqual(headers["Authorization"], "Token test-token")
        self.assertEqual(body, "measurement value=1i 123")

    def test_auth_failure_is_not_retried_or_leaked(self):
        self.server.code = 401
        with self.assertRaises(DatabaseError) as caught:
            self.client.write("measurement value=1i")
        self.assertFalse(caught.exception.retryable)
        self.assertEqual(str(caught.exception), "InfluxDB HTTP 401")

    def test_server_failure_is_retryable(self):
        self.server.code = 503
        with self.assertRaises(DatabaseError) as caught:
            self.client.write("measurement value=1i")
        self.assertTrue(caught.exception.retryable)


class FakeClient:
    settings = Settings("http://localhost:8087", "test-token")

    def __init__(self, fail_count=0, permanent=False):
        self.fail_count = fail_count
        self.permanent = permanent
        self.calls = []

    def write(self, payload):
        self.calls.append(payload)
        if self.permanent or len(self.calls) <= self.fail_count:
            raise DatabaseError("Simulated unavailable database", retryable=not self.permanent)


class DatabaseTests(unittest.TestCase):
    def submit(self, writer, event=None):
        return writer.submit(event or sample_event(), completed=0, rejected=0, jam_count=0)

    def test_measurements_fields_and_escaping(self):
        payload = encode_event(sample_event("Rejected", InspectionReadings(5, 11, False)),
                               completed=2, rejected=1, jam_count=0, session="a,b", line="Line A")
        self.assertIn('line=Line\\ A,session=a\\,b', payload)
        self.assertIn('reason="Example \\"quoted\\" reason"', payload)
        self.assertIn("rejected_delta=1i", payload)
        self.assertIn("sensor_response_ms=11.0", payload)
        self.assertIn("buttons_passed=false,accepted=false", payload)
        self.assertEqual(len(payload.splitlines()), 2)

    def test_fault_has_separate_machine_measurement(self):
        payload = encode_event(sample_event("Fault"), completed=0, rejected=0,
                               jam_count=1, session="session")
        self.assertIn("mouse_machine_events", payload)
        self.assertIn("fault_count=1i", payload)

    def test_retry_uses_identical_payload_and_succeeds(self):
        client = FakeClient(fail_count=1)
        writer = DatabaseWriter(client, retry_delay=0)
        try:
            self.submit(writer)
            self.assertTrue(writer.wait_idle())
            self.assertEqual(writer.snapshot().written, 1)
            self.assertEqual(client.calls[0], client.calls[1])
        finally:
            writer.close()

    def test_exhaustion_and_later_recovery_are_counted(self):
        client = FakeClient(fail_count=3)
        writer = DatabaseWriter(client, retry_delay=0)
        try:
            self.submit(writer)
            self.assertTrue(writer.wait_idle())
            self.assertEqual(writer.snapshot().failed, 1)
            self.submit(writer)
            self.assertTrue(writer.wait_idle())
            status = writer.snapshot()
            self.assertEqual((status.written, status.failed, status.last_error), (1, 1, ""))
        finally:
            writer.close()

    def test_permanent_failure_only_attempted_once(self):
        client = FakeClient(permanent=True)
        writer = DatabaseWriter(client, retry_delay=0)
        try:
            self.submit(writer)
            self.assertTrue(writer.wait_idle())
            self.assertEqual(len(client.calls), 1)
            self.assertEqual(writer.snapshot().failed, 1)
        finally:
            writer.close()

    def test_queue_is_bounded_and_submit_never_waits_for_network(self):
        entered, release = Event(), Event()
        client = FakeClient()
        def block_write(payload):
            entered.set()
            release.wait(2)
        client.write = block_write
        writer = DatabaseWriter(client, queue_size=1)
        try:
            self.submit(writer)
            self.assertTrue(entered.wait(1))
            self.assertTrue(self.submit(writer))
            self.assertFalse(self.submit(writer))
            self.assertEqual(writer.snapshot().dropped, 1)
        finally:
            release.set()
            writer.close(2)

    def test_settings_hide_token_and_validate_url(self):
        self.assertNotIn("test-token", repr(FakeClient.settings))
        with self.assertRaises(ValueError):
            Settings("http://user:password@localhost", "token")
        with self.assertRaises(ValueError):
            Settings("http://localhost", "")

    def test_env_is_literal_and_does_not_execute(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / ".env"
            path.write_text('# comment\nNAME="literal-value"\nOTHER=$(nothing)\n')
            self.assertEqual(read_env(path), {"NAME": "literal-value", "OTHER": "$(nothing)"})

    def test_hmi_keeps_ticking_during_slow_database_write(self):
        entered, release = Event(), Event()
        client = FakeClient()
        def slow_write(payload):
            entered.set()
            release.wait(3)
        client.write = slow_write
        writer = DatabaseWriter(client)
        root = tk.Tk()
        root.withdraw()
        errors = []
        root.report_callback_exception = lambda *args: errors.append(args)
        app = MouseHMI(root, ProductionLine(seed=42), interval_ms=5, database=writer)
        try:
            app.start()
            root.after(200, app.stop)
            root.after(250, root.quit)
            root.mainloop()
            self.assertTrue(entered.is_set())
            self.assertGreater(len(app.log.get_children()), 3)
            self.assertEqual(errors, [])
            self.assertIsNone(app._timer_id)
        finally:
            release.set()
            writer.wait_idle()
            app.close()


if __name__ == "__main__":
    unittest.main()
