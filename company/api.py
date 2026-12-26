"""What the service can see and do: the ingestor's database for the stream, HTTP for the rest."""
from __future__ import annotations

import json
import time

from ground_segment import db as gdb
from ground_segment.client import MAX_ACTIONS_PER_BATCH, ApiError, SpaceRaceClient


class LiveApi:
    class Rejected(RuntimeError):
        """The server definitely refused the batch (4xx): nothing was queued."""

    def __init__(self, db_path=None):
        self.http = SpaceRaceClient()
        self.conn = gdb.connect(db_path)
        self._snap = (0.0, None)

    # -- stream, from the local database
    def latest_seq(self) -> int:
        """Insertion order of the newest stored receipt (survives stream epoch changes)."""
        return self.conn.execute("SELECT COALESCE(MAX(rowid), 0) FROM action_receipts").fetchone()[0]

    def receipts_after(self, mark: int) -> list[dict]:
        """Receipts stored after `mark`. A negative mark means "with a tick above -mark"."""
        if mark < 0:
            rows = self.conn.execute("SELECT raw_json FROM action_receipts WHERE tick > ? ORDER BY rowid", (-mark,))
        else:
            rows = self.conn.execute("SELECT raw_json FROM action_receipts WHERE rowid > ? ORDER BY rowid", (mark,))
        return [json.loads(r[0]) for r in rows]

    def pulse(self) -> dict | None:
        r = self.conn.execute("SELECT payload_json FROM stream_packets WHERE kind='telemetry_pulse' ORDER BY rowid DESC LIMIT 1").fetchone()
        return json.loads(r[0]) if r else None

    def pulses(self, n=40) -> list[dict]:
        rows = self.conn.execute("SELECT payload_json FROM stream_packets WHERE kind='telemetry_pulse' ORDER BY rowid DESC LIMIT ?", (n,)).fetchall()
        return [json.loads(r[0]) for r in rows][::-1]

    def packets(self, kind, after=0) -> list[tuple[int, dict]]:
        rows = self.conn.execute("SELECT rowid, payload_json FROM stream_packets WHERE kind=? AND rowid > ? ORDER BY rowid", (kind, after)).fetchall()
        return [(r[0], json.loads(r[1])) for r in rows]

    def prune(self, keep_ticks=3000):
        t = (self.pulse() or {}).get("tick", 0) - keep_ticks
        with self.conn:
            for table in ("stream_packets", "telemetry"):
                self.conn.execute(f"DELETE FROM {table} WHERE tick < ?", (t,))

    # -- HTTP reads
    def snapshot(self, max_age=7.0) -> dict:
        """Compact company state. At most one pull per ~2 ticks: six are free per eight ticks."""
        at, snap = self._snap
        if snap is None or time.monotonic() - at > max_age:
            snap = self.http._request("GET", "/v1/company/telemetry", retry=True)
            self._snap = (time.monotonic(), snap)
        return snap

    def catalog(self) -> dict:
        return self.http._request("GET", "/v1/catalog", retry=True)

    def macro(self) -> dict:
        return self.http._request("GET", "/v1/market/macro", retry=True)["sectors"]

    def leaderboard(self) -> dict:
        return self.http._request("GET", "/v1/leaderboard", retry=True)

    def own_score(self, company_id) -> dict:
        row = next((x["score"] for x in self.leaderboard()["leaderboard"] if x["score"]["company_id"] == company_id), {})
        return {k: round(row[k]) for k in ("net_economic_value", "physical_off_earth_assets_value", "infrastructure_value", "inventory_value") if k in row}

    # -- writes
    def submit(self, actions, key) -> dict:
        self._snap = (0.0, None)  # whatever we knew is about to change
        if not 1 <= len(actions) <= MAX_ACTIONS_PER_BATCH:      # our own client would refuse it: a certain no, not an unknown
            raise self.Rejected(f"{len(actions)} actions in one batch, the limit is {MAX_ACTIONS_PER_BATCH}")
        try:
            return self.http.submit_actions(actions, key)
        except ApiError as exc:
            if exc.status_code in (400, 401, 402, 403, 404, 422):
                raise self.Rejected(str(exc)) from exc
            raise

    def stand(self, body) -> dict:
        return self.http.flight_stand(body)

    def site_stand(self, body) -> dict:
        """One paid run of the stand for site programs, $750. Sent once: a lost answer may have been billed."""
        return self.http._request("POST", "/v1/company/test-stand/autonomy", retry=False, json=body, timeout=60.0)
