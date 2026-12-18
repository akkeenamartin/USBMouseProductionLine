# Initial live check correction

This is a summary, not a verbatim console transcript.
The first live verification passed the deterministic write/read-back baseline,
then stopped at `assert writer.wait_idle(15)` in the outage check. Its finally
block restarted the USB mouse database. The probe's timeout/drain budget was
corrected and the full check rerun successfully. The successful run is recorded
in influx-live-verification.txt and influx-verification.json.
