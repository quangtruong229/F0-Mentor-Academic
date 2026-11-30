"""SSI request scope, ledger and Summary bar validation."""
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

from data_acquisition_v4 import campaign


ROOT = Path(__file__).resolve().parents[1]


LANE = ROOT / "data_acquisition_v4/hose_pilot20_v1"


MAX_ATTEMPTS = 65


VN = ZoneInfo("Asia/Ho_Chi_Minh")


BAR_FIELDS = ("symbol", "date", "open", "high", "low", "close", "volume", "value")


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class PilotTransport:
    """Scope and persist every HTTP attempt, including retries and token renewals."""

    def __init__(self, db, transport, queries, lane=LANE, max_attempts=None):
        self.db, self.transport, self.queries, self.lane = db, transport, queries, lane
        self.max_attempts = max_attempts
        db.execute("""CREATE TABLE IF NOT EXISTS pilot_http (
            attempt INTEGER PRIMARY KEY, endpoint TEXT, query TEXT, started_utc TEXT,
            finished_utc TEXT, status TEXT, response_sha256 TEXT
        )""")

    def request(self, method, url, *, params=None, **kwargs):
        if not url.startswith(campaign.BASE + "/"):
            raise campaign.RequestError("Host outside the pilot allowlist")
        endpoint = url.removeprefix(campaign.BASE + "/")
        key = campaign.encode(params)
        if ((method, endpoint, key) not in self.queries
                and (method, endpoint, params) != ("POST", "auth/token", None)):
            raise campaign.RequestError("Endpoint or query outside the pilot allowlist")
        if (self.lane / "pause.request").exists():
            raise campaign.RequestError("Pilot paused, checkpoint preserved")
        with self.db:
            counter = self.db.execute("SELECT count(*) FROM pilot_http").fetchone()[0]
            if self.max_attempts is not False and counter >= (MAX_ATTEMPTS if self.max_attempts is None else self.max_attempts):
                raise campaign.RequestError("Pilot HTTP attempt budget exhausted")
            attempt = self.db.execute("INSERT INTO pilot_http(endpoint,query,started_utc) VALUES (?,?,?)",
                                      (endpoint, key, utc_now())).lastrowid
        try:
            response = self.transport.request(method, url, params=params, **kwargs)
        except requests.RequestException as error:
            self.finish(attempt, type(error).__name__, None)
            raise
        digest = sha256(response.content).hexdigest() if method == "GET" and response.status_code == 200 else None
        self.finish(attempt, str(response.status_code), digest)
        return response

    def finish(self, attempt, status, digest):
        with self.db:
            self.db.execute("UPDATE pilot_http SET finished_utc=?,status=?,response_sha256=? WHERE attempt=?",
                            (utc_now(), status, digest, attempt))


def market_day(value):
    return date.fromisoformat(str(value).replace("/", "-"))


def bar(row, ticker, allowed):
    day = market_day(row["tradingDate"])
    if row["symbol"] != ticker or day not in allowed:
        raise ValueError("Symbol or session outside the job")
    op, hi, lo, cl, volume = (Decimal(str(row[key])) for key in ("open", "high", "low", "close", "totalMatch"))
    value = row.get("totalMatchValue")
    value = Decimal(str(value)) if value not in (None, "") else None
    if (not all(item.is_finite() for item in (op, hi, lo, cl, volume))
            or not 0 < lo <= min(op, cl) <= max(op, cl) <= hi or volume < 0
            or (value is not None and (not value.is_finite() or value < 0))):
        raise ValueError("Invalid OHLC or volume/value")
    return dict(zip(BAR_FIELDS, (ticker, day.isoformat(), op, hi, lo, cl, volume, value)))
