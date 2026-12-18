"""Regenerate the provisioned dashboard JSON using the Python standard library."""
import json
from pathlib import Path

SOURCE = {"type": "influxdb", "uid": "usb-mouse-influx"}
BASE = ('from(bucket: v.defaultBucket)\n'
        '  |> range(start: v.timeRangeStart, stop: v.timeRangeStop)\n'
        '  |> filter(fn: (r) => r.session =~ /^${session:regex}$/)\n')


def count_stream(measurement, field, name="counted"):
    return (f'{name} = {BASE}'
            f'  |> filter(fn: (r) => r._measurement == "{measurement}" and r._field == "{field}")\n'
            '  |> keep(columns: ["_value"])\n'
            f'{name}_sum = union(tables: [array.from(rows: [{{_value: 0}}]), {name}])\n'
            '  |> group(columns: [])\n  |> sum(column: "_value")\n')


def counter_query(measurement, field):
    return 'import "array"\n' + count_stream(measurement, field) + 'counted_sum'


def panel(panel_id, title, kind, query, x, y, w, h, unit="short", description=""):
    return {"id": panel_id, "title": title, "type": kind, "datasource": SOURCE,
            "description": description, "gridPos": {"x": x, "y": y, "w": w, "h": h},
            "targets": [{"refId": "A", "datasource": SOURCE, "query": query}],
            "fieldConfig": {"defaults": {"unit": unit,
                "color": {"mode": "palette-classic"}, "custom": {}}, "overrides": []},
            "options": {}}


def build():
    panels = []
    stats = (("Completed mice", "mouse_production", "completed_delta", "green"),
             ("Rejected mice", "mouse_production", "rejected_delta", "red"))
    for index, (title, measurement, field, color) in enumerate(stats):
        item = panel(index + 1, title, "stat", counter_query(measurement, field),
                     index * 6, 0, 6, 4, description="Stored finish events in the selected time range and sessions; excludes unconfirmed offline events.")
        item["fieldConfig"]["defaults"].update({"color": {"mode": "fixed", "fixedColor": color}, "decimals": 0})
        panels.append(item)
    rate = ('import "array"\n' + count_stream("mouse_production", "completed_delta", "completed")
            + count_stream("mouse_production", "rejected_delta", "rejected")
            + 'c = completed_sum |> findRecord(fn: (key) => true, idx: 0)\n'
            + 'r = rejected_sum |> findRecord(fn: (key) => true, idx: 0)\n'
            + 'total = float(v: c._value + r._value)\n'
            + 'array.from(rows: [{_value: if total > 0.0 then 100.0 * float(v: r._value) / total else 0.0}])')
    panels.append(panel(3, "Rejection rate (%)", "stat", rate, 12, 0, 6, 4, "percent",
                        "Rejected / (completed + rejected) stored finish events in this time range. No finished events displays 0% (not a measured yield)."))
    panels[-1]["fieldConfig"]["defaults"].update({"decimals": 1, "color": {"mode": "fixed", "fixedColor": "orange"}})
    panels.append(panel(4, "Conveyor jam count", "stat", counter_query("mouse_machine_events", "fault_count"),
                        18, 0, 6, 4, description="Stored conveyor-fault events in the selected time range and sessions."))
    panels[-1]["fieldConfig"]["defaults"].update({"decimals": 0, "color": {"mode": "fixed", "fixedColor": "yellow"}})
    for item in panels:
        item["options"] = {"reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
                           "colorMode": "value", "graphMode": "none", "textMode": "value"}
    for panel_id, title, field, unit, x, y in (
            (5, "USB supply voltage (V)", "usb_voltage", "volt", 0, 4),
            (6, "Optical sensor response (ms)", "sensor_response_ms", "ms", 12, 4),
            (7, "Button test pass rate (%)", "buttons_passed", "percent", 0, 12)):
        query = BASE + f'  |> filter(fn: (r) => r._measurement == "mouse_inspection" and r._field == "{field}")\n'
        if field == "buttons_passed":
            query += '  |> map(fn: (r) => ({r with _value: if r._value then 100.0 else 0.0}))\n'
        query += ('  |> group(columns: ["_field"])\n'
                  '  |> aggregateWindow(every: v.windowPeriod, fn: mean, createEmpty: false)\n'
                  '  |> keep(columns: ["_time", "_value"])')
        item = panel(panel_id, title, "timeseries", query, x, y, 12, 8, unit,
                     "Simulated QC readings. Points are time-window means across selected sessions. Gaps are not filled. Teaching limits are not validated product specifications.")
        item["options"] = {"legend": {"displayMode": "hidden"}, "tooltip": {"mode": "single"}}
        item["fieldConfig"]["defaults"]["custom"] = {"drawStyle": "line", "lineWidth": 2,
                    "fillOpacity": 10, "showPoints": "always", "pointSize": 5, "spanNulls": False}
        if field == "buttons_passed":
            item["fieldConfig"]["defaults"].update({"min": 0, "max": 100, "decimals": 1})
        panels.append(item)
    table_query = (BASE + '  |> filter(fn: (r) => r._measurement == "mouse_production")\n'
                   '  |> filter(fn: (r) => r.result == "Rejected" or r.result == "Fault")\n'
                   '  |> filter(fn: (r) => r._field == "reason" or r._field == "stage" or r._field == "mouse_id")\n'
                   '  |> pivot(rowKey: ["_time", "session", "result"], columnKey: ["_field"], valueColumn: "_value")\n'
                   '  |> group(columns: [])\n  |> sort(columns: ["_time"], desc: true)\n'
                   '  |> limit(n: 10)\n  |> keep(columns: ["_time", "mouse_id", "result", "stage", "reason"])')
    item = panel(8, "Recent rejection and fault reasons", "table", table_query, 12, 12, 12, 8,
                 description="Latest 10 stored rejections/faults in this selection. Mouse ID 0 means no unit was active at the machine fault.")
    item["options"] = {"showHeader": True, "cellHeight": "md", "sortBy": [{"displayName": "Time", "desc": True}]}
    for name, display in (("_time", "Time"), ("mouse_id", "Mouse"), ("result", "Result"), ("stage", "Stage"), ("reason", "Reason")):
        item["fieldConfig"]["overrides"].append({"matcher": {"id": "byName", "options": name},
                    "properties": [{"id": "displayName", "value": display}]})
    panels.append(item)
    return {"uid": "usb-mouse-production", "title": "USB Mouse Production Monitoring",
            "description": "Simulated production. Panels count only stored events in the selected time range and sessions; All includes verification sessions. HMI counters are current-run totals, so they can differ. No durable offline replay.",
            "tags": ["USB mouse", "simulation"], "timezone": "browser", "schemaVersion": 39,
            "version": 1, "editable": False, "refresh": "5s", "time": {"from": "now-1h", "to": "now"},
            "annotations": {"list": []}, "panels": panels,
            "templating": {"list": [{"name": "session", "label": "Run / session", "type": "query",
              "datasource": SOURCE, "refresh": 2, "multi": False, "includeAll": True, "allValue": ".*",
              "current": {"selected": True, "text": "All", "value": "$__all"},
              "query": 'import "influxdata/influxdb/schema"\nschema.tagValues(bucket: v.defaultBucket, tag: "session", start: v.timeRangeStart, stop: v.timeRangeStop)',
              "definition": "Sessions containing stored events in the selected time range", "options": []}]}}


if __name__ == "__main__":
    destination = Path(__file__).with_name("dashboards") / "usb-mouse.json"
    destination.parent.mkdir(exist_ok=True)
    destination.write_text(json.dumps(build(), indent=2) + "\n", encoding="utf-8")
    print("Generated grafana/dashboards/usb-mouse.json")
