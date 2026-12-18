"""InfluxDB v2 HTTP storage with bounded background writes.

No third-party packages are needed. The queue is memory-only: interrupted or
exhausted writes may be lost. Retry uses identical timestamps for idempotence.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
import os
from pathlib import Path
from queue import Empty, Full, Queue
from threading import Event, Lock, Thread
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import ProxyHandler, Request, build_opener
from uuid import uuid4

from production import ProductionEvent


def read_env(path):
    """Read literal KEY=VALUE settings; no shell expansion or execution."""
    values = {}
    path = Path(path)
    if path.exists():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                key, separator, value = line.partition("=")
                if not separator:
                    raise ValueError("Invalid .env entry: expected KEY=VALUE.")
                value = value.strip()
                if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                    value = value[1:-1]
                values[key.strip()] = value
    return values


@dataclass(frozen=True)
class Settings:
    url: str
    token: str = field(repr=False)
    org: str = "usb-mouse"
    bucket: str = "mouse-production"
    line: str = "A"
    timeout: float = 1.0

    def __post_init__(self):
        parsed = urlsplit(self.url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError("INFLUX_URL must be an HTTP(S) URL without embedded credentials.")
        if parsed.query or parsed.fragment or parsed.path not in ("", "/"):
            raise ValueError("INFLUX_URL must contain only scheme, host and optional port.")
        if not self.token or self.token.startswith("replace-"):
            raise ValueError("Create local settings with python init_env.py first.")
        if not all((self.org, self.bucket, self.line)) or not 0 < self.timeout <= 30:
            raise ValueError("Database settings contain empty names or an invalid timeout.")

    @classmethod
    def from_env(cls, path=None):
        values = read_env(path or Path(__file__).with_name(".env"))
        values.update(os.environ)
        return cls(values.get("INFLUX_URL", "http://localhost:8087"),
                   values.get("INFLUX_TOKEN", ""), values.get("INFLUX_ORG", "usb-mouse"),
                   values.get("INFLUX_BUCKET", "mouse-production"), values.get("PRODUCTION_LINE", "A"))


class DatabaseError(RuntimeError):
    def __init__(self, message, *, retryable=True):
        super().__init__(message)
        self.retryable = retryable


class InfluxHTTP:
    def __init__(self, settings):
        self.settings = settings
        self._opener = build_opener(ProxyHandler({}))

    def _request(self, path, body=None, content_type="text/plain; charset=utf-8"):
        headers = {"Authorization": "Token " + self.settings.token,
                   "Content-Type": content_type, "Accept": "application/csv"}
        request = Request(self.settings.url.rstrip("/") + path,
                          data=body.encode("utf-8") if body is not None else None,
                          headers=headers)
        try:
            with self._opener.open(request, timeout=self.settings.timeout) as response:
                return response.read().decode("utf-8")
        except HTTPError as error:
            # Never log response bodies, credentials or request headers.
            code = error.code
            error.close()
            raise DatabaseError(f"InfluxDB HTTP {code}",
                                retryable=code in (408, 429) or code >= 500) from None
        except (URLError, OSError, TimeoutError):
            raise DatabaseError("InfluxDB connection unavailable or timed out") from None

    def write(self, payload):
        query = urlencode({"org": self.settings.org, "bucket": self.settings.bucket, "precision": "us"})
        self._request("/api/v2/write?" + query, payload)

    def query(self, flux):
        return self._request("/api/v2/query?" + urlencode({"org": self.settings.org}),
                             flux, "application/vnd.flux")

    def health(self):
        return json.loads(self._request("/health"))["status"] == "pass"


def _tag(value):
    value = str(value).replace("\r", " ").replace("\n", " ")
    return value.replace("\\", "\\\\").replace(" ", "\\ ").replace(",", "\\,").replace("=", "\\=")


def _string(value):
    value = str(value).replace("\r", " ").replace("\n", " ")
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def encode_event(event, *, completed, rejected, jam_count, session, line="A"):
    """Serialize stable field types, UTC microseconds and session-separated data."""
    delta = event.timestamp.astimezone(timezone.utc) - datetime(1970, 1, 1, tzinfo=timezone.utc)
    timestamp = (delta.days * 86400 + delta.seconds) * 1_000_000 + delta.microseconds
    tags = f"line={_tag(line)},session={_tag(session)}"
    total = completed + rejected
    fields = [f"mouse_id={event.mouse_id or 0}i", f"stage_number={event.stage_number or 0}i",
              f"stage={_string(event.stage)}", f"reason={_string(event.defect_reason)}",
              f"completed_total={completed}i", f"rejected_total={rejected}i",
              f"rejection_rate={100.0 * rejected / total if total else 0.0}",
              f"jam_total={jam_count}i", "event_count=1i",
              f"completed_delta={int(event.result == 'Completed')}i",
              f"rejected_delta={int(event.result == 'Rejected')}i"]
    points = [f"mouse_production,{tags},result={_tag(event.result)} {','.join(fields)} {timestamp}"]
    if event.readings is not None:
        readings = event.readings
        points.append(f"mouse_inspection,{tags} mouse_id={event.mouse_id}i,"
                      f"usb_voltage={float(readings.usb_voltage)},"
                      f"sensor_response_ms={float(readings.sensor_response_ms)},"
                      f"buttons_passed={str(readings.buttons_passed).lower()},"
                      f"accepted={str(event.result != 'Rejected').lower()} {timestamp}")
    if event.result == "Fault":
        points.append(f"mouse_machine_events,{tags},machine=Conveyor "
                      f"reason={_string(event.defect_reason)},fault_count=1i {timestamp}")
    return "\n".join(points)


@dataclass(frozen=True)
class WriteStatus:
    written: int
    failed: int
    dropped: int
    pending: int
    last_error: str


class DatabaseWriter:
    def __init__(self, client, *, queue_size=500, max_attempts=3, retry_delay=0.2):
        if queue_size < 1 or max_attempts < 1 or retry_delay < 0:
            raise ValueError("Invalid writer limits.")
        self.client = client
        self.session = str(uuid4())
        self.max_attempts = max_attempts
        self.retry_delay = retry_delay
        self._queue = Queue(maxsize=queue_size)
        self._stop = Event()
        self._lock = Lock()
        self._written = self._failed = self._dropped = 0
        self._last_error = ""
        self._thread = Thread(target=self._run, name="influx-writer", daemon=True)
        self._thread.start()

    def submit(self, event, *, completed, rejected, jam_count):
        payload = encode_event(event, completed=completed, rejected=rejected,
                               jam_count=jam_count, session=self.session, line=self.client.settings.line)
        with self._lock:
            if self._stop.is_set():
                self._dropped += 1
                return False
            try:
                self._queue.put_nowait(payload)
                return True
            except Full:
                self._dropped += 1
                return False

    def snapshot(self):
        with self._lock:
            return WriteStatus(self._written, self._failed, self._dropped,
                               self._queue.unfinished_tasks, self._last_error)

    def _run(self):
        try:
            while not self._stop.is_set():
                try:
                    payload = self._queue.get(timeout=0.1)
                except Empty:
                    continue
                success = False
                error_message = "Writer stopped before confirmation"
                try:
                    for attempt in range(self.max_attempts):
                        if self._stop.is_set():
                            break
                        try:
                            self.client.write(payload)
                            success = True
                            break
                        except DatabaseError as error:
                            error_message = str(error)
                            if not error.retryable or attempt == self.max_attempts - 1:
                                break
                            if self._stop.wait(self.retry_delay * (2 ** attempt)):
                                break
                        except Exception:
                            error_message = "Unexpected database writer error"
                            break
                    with self._lock:
                        if success:
                            self._written += 1
                            self._last_error = ""
                        else:
                            self._failed += 1
                            self._last_error = error_message
                finally:
                    self._queue.task_done()
        finally:
            with self._lock:
                while True:
                    try:
                        self._queue.get_nowait()
                    except Empty:
                        break
                    self._dropped += 1
                    self._queue.task_done()

    def wait_idle(self, timeout=5):
        """For checks/controlled shutdown only; never called by the Tk event loop."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self._queue.unfinished_tasks == 0:
                return True
            time.sleep(0.01)
        return self._queue.unfinished_tasks == 0

    def close(self, timeout=0.1):
        self._stop.set()
        self._thread.join(timeout)
