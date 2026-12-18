"""Verify provisioned panels through Grafana's actual datasource query API."""
import base64
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

from database import DatabaseWriter, InfluxHTTP, Settings, read_env
from production import InspectionReadings, ProductionLine

ROOT = Path(__file__).resolve().parent
UID = "usb-mouse-production"
DS_UID = "usb-mouse-influx"


class GrafanaAPI:
    def __init__(self):
        values = read_env(ROOT / ".env")
        values.update(os.environ)
        self.url = "http://localhost:" + values.get("GRAFANA_PORT", "3001")
        credentials = values["GRAFANA_ADMIN_USER"] + ":" + values["GRAFANA_ADMIN_PASSWORD"]
        self._authorization = "Basic " + base64.b64encode(credentials.encode()).decode()
        self._opener = build_opener(ProxyHandler({}))

    def request(self, path, body=None, *, anonymous=False):
        headers = {"Content-Type": "application/json"}
        if not anonymous:
            headers["Authorization"] = self._authorization
        request = Request(self.url + path, headers=headers,
                          data=json.dumps(body).encode() if body is not None else None)
        try:
            with self._opener.open(request, timeout=20) as response:
                return json.load(response)
        except HTTPError as error:
            code = error.code
            error.close()
            raise RuntimeError(f"Grafana API HTTP {code}") from None

    def query(self, query, session, start, stop):
        query = query.replace("${session:regex}", session)
        body = {"from": str(int(start.timestamp() * 1000)),
                "to": str(int(stop.timestamp() * 1000)),
                "queries": [{"refId": "A", "datasource": {"type": "influxdb", "uid": DS_UID},
                             "query": query, "intervalMs": 1000, "maxDataPoints": 1000}]}
        response = self.request("/api/ds/query", body)
        result = response["results"]["A"]
        if result.get("error") or result.get("status", 200) != 200:
            raise RuntimeError("Grafana datasource query failed: " + str(result.get("error", "unknown error")))
        return result


def numeric_values(result):
    values = []
    for frame in result.get("frames", []):
        for field, column in zip(frame["schema"]["fields"], frame["data"]["values"]):
            if field.get("type") == "number":
                values.extend(value for value in column if value is not None)
    return values


def write_fixture():
    line = ProductionLine(seed=7, defect_probabilities=(0,) * 6)
    writer = DatabaseWriter(InfluxHTTP(Settings.from_env()))
    line.start()
    def submit(event, jam_count=0):
        assert writer.submit(event, completed=line.completed, rejected=line.rejected, jam_count=jam_count)
    try:
        for _ in range(2):
            for stage in range(6):
                submit(line.step(readings=InspectionReadings(5, 6, True)) if stage == 4 else line.step())
        for _ in range(4):
            submit(line.step())
        submit(line.step(readings=InspectionReadings(4.5, 12, False)))
        submit(line.step())
        submit(line.simulate_conveyor_jam(), 1)
        assert writer.wait_idle(20), "Fixture writes did not finish"
        status = writer.snapshot()
        assert (status.written, status.failed, status.dropped) == (19, 0, 0)
        return writer.session
    finally:
        writer.close()


def verify(*, session=None):
    api = GrafanaAPI()
    assert api.request("/api/health")["database"] == "ok"
    source = api.request("/api/datasources/uid/" + DS_UID)
    assert source["jsonData"]["version"] == "Flux"
    assert source.get("secureJsonFields", {}).get("token"), "Datasource token missing"
    assert api.request("/api/datasources/uid/" + DS_UID + "/health")["status"] == "OK"
    dashboard = api.request("/api/dashboards/uid/" + UID, anonymous=True)["dashboard"]
    expected_dashboard = json.loads((ROOT / "grafana/dashboards/usb-mouse.json").read_text(encoding="utf-8"))
    assert len(dashboard["panels"]) == 8
    assert [p["targets"] for p in dashboard["panels"]] == [p["targets"] for p in expected_dashboard["panels"]]
    session = session or write_fixture()
    start = datetime.now(timezone.utc) - timedelta(hours=1)
    stop = datetime.now(timezone.utc) + timedelta(seconds=2)
    expected = {1: 2, 2: 1, 3: 100 / 3, 4: 1}
    checks = []
    all_results = {}
    for panel in dashboard["panels"]:
        panel_id = panel["id"]
        result = api.query(panel["targets"][0]["query"], session, start, stop)
        values = numeric_values(result)
        if panel_id in expected:
            assert len(values) == 1 and abs(values[0] - expected[panel_id]) < 0.0001, (panel["title"], values)
        elif panel_id in (5, 6, 7):
            assert values, (panel["title"], "No time-series data")
            if panel_id == 5:
                assert min(values) >= 4.5 and max(values) <= 5
            elif panel_id == 6:
                assert min(values) >= 6 and max(values) <= 12
            else:
                assert min(values) >= 0 and max(values) <= 100
        else:
            encoded = json.dumps(result)
            assert "Conveyor jam" in encoded and "Button functional test failed" in encoded
        checks.append({"panel": panel["title"], "result": "PASS", "numeric_values": values})
        all_results[str(panel_id)] = result
    # Empty sessions must yield zero in stats instead of errors or stale totals.
    for panel in dashboard["panels"][:4]:
        result = api.query(panel["targets"][0]["query"], "no-such-session", start, stop)
        assert numeric_values(result) == [0] or numeric_values(result) == [0.0]
    # Session dropdown must query the real datasource successfully too.
    variable = api.query(dashboard["templating"]["list"][0]["query"], session, start, stop)
    assert session in json.dumps(variable)
    result = {"result": "PASS", "fixture_session": session, "expected_completed": 2,
              "expected_rejected": 1, "expected_rejection_rate": 100 / 3,
              "expected_jams": 1, "panel_checks": checks, "empty_stats_are_zero": True,
              "session_dropdown_verified": True, "anonymous_viewer_can_read_dashboard": True,
              "provisioned_queries_match_json": True,
              "scope": "Fixture session only; All can include other stored simulation/verification runs."}
    results = ROOT / "docs" / "test-results"
    results.mkdir(parents=True, exist_ok=True)
    (results / "grafana-verification.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    (results / "grafana-query-results.json").write_text(json.dumps(all_results, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))
    return result


if __name__ == "__main__":
    verify()
