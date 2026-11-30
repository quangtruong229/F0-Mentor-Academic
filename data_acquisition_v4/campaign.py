"""SSI FastConnect DATA transport, pagination and checkpoint locking."""
import base64
from contextlib import contextmanager
import gzip
import hashlib
import json
import math
from collections import defaultdict
from datetime import date, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
import random
import sqlite3
import time

import requests


OUT = Path("data_acquisition_v4")


BASE = "https://api.ssi.com.vn/api/v3"


def encode(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def date_query(start, end, intraday=False):
    suffix = (" 00:00:00", " 23:59:59") if intraday else ("", "")
    return dict(zip(("from", "to"), (
        day.strftime("%Y/%m/%d") + tail for day, tail in zip((start, end), suffix)
    )))


def seconds_until(value, now):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    for divisor in (1, 1000):
        delta = number / divisor - now
        if -5 <= delta <= 86400:
            return max(0, delta), "unix_seconds" if divisor == 1 else "unix_ms"
    if 0 <= number <= 3600:
        return number, "relative_seconds"
    return None


def retry_after(value, now):
    try:
        delay = float(value)
        return delay if math.isfinite(delay) and delay >= 0 else 0
    except (TypeError, ValueError):
        try:
            stamp = parsedate_to_datetime(value)
            return max(0, stamp.astimezone(timezone.utc).timestamp() - now)
        except (TypeError, ValueError, OverflowError):
            return 0


def quota_cooldown(reset, limit, remaining, retry, status, now, fallback=4):
    parsed = seconds_until(reset, now)
    delay = fallback
    try:
        left = int(remaining)
        if parsed and 0 <= left <= int(limit):
            span, _ = parsed
            delay = span + 1 if left <= 1 else max(0.2, (span + 1) / (left - 1))
    except (TypeError, ValueError):
        pass
    if not parsed and remaining in ("0", "1"):
        delay = max(delay, 65)
    if str(status) == "429":
        delay = max(delay, parsed[0] + 1 if parsed else 65)
    return max(delay, retry_after(retry, now))


def token_expiration(token):
    """Read the JWT expiry as a refresh hint; SSI still validates authentication."""
    try:
        _, payload, _ = token.split(".")
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        expires = claims.get("exp")
        if type(expires) in (int, float) and math.isfinite(expires):
            return expires
    except (ValueError, AttributeError, OverflowError):
        pass
    return None


class RequestError(Exception):
    pass


class Client:
    def __init__(self, db, session=None, fallback=4, *, shared_pacing=False):
        self.db = db
        self.session = session if session is not None else requests.Session()
        self.ready = defaultdict(float)
        self.token = None
        self.token_expires = None
        self.fallback = fallback
        self.shared_pacing = shared_pacing
        self.next_request = 0
        self.throttled = False

    def cooldown(self, reset, limit, remaining, retry, status, now):
        # With no verified reset timestamp, don't accelerate on counts alone.
        parsed = seconds_until(reset, now)
        if self.shared_pacing and (not parsed or parsed[1] == "relative_seconds"):
            reset = None
        delay=quota_cooldown(reset, limit, remaining, retry, status, now, self.fallback)
        return max(delay,self.fallback) if self.throttled else delay

    def restore_pacing(self):
        """Retain cooldowns from committed response headers across a checkpoint restart."""
        rows = self.db.execute("""SELECT endpoint,timestamp,rate_reset,rate_limit,rate_remaining,retry_after,http_status
            FROM stats WHERE rowid IN (SELECT max(rowid) FROM stats GROUP BY endpoint)""")
        global_hold=0
        for endpoint, stamp, reset, limit, remaining, retry, status in rows:
            delay = self.cooldown(reset, limit, remaining, retry, status, stamp)
            remaining_delay=max(0, delay-max(0,time.time()-stamp))
            self.ready[endpoint] = time.monotonic() + remaining_delay
            if status=="429" or retry or remaining in ("0","1"):
                global_hold=max(global_hold,remaining_delay)
        if self.shared_pacing:
            self.throttled=global_hold>0
            last = self.db.execute("SELECT max(timestamp) FROM stats").fetchone()[0]
            if last is not None:
                self.next_request = time.monotonic() + max(global_hold,self.fallback-max(0,time.time()-last))

    def auth(self):
        import os
        key, secret = (os.getenv(name) for name in ("SSI_API_KEY", "SSI_API_SECRET"))
        if not key or not secret:
            raise RequestError("Missing SSI_API_KEY or SSI_API_SECRET")
        response = self.request("auth/token", "POST", payload={"apiKey": key, "apiSecret": secret})
        try:
            body = response.json()
            token_data=body if body.get("accessToken") else (body.get("data") or {})
            self.token=token_data.get("accessToken")
        except (ValueError, AttributeError):
            raise RequestError("Invalid authentication response") from None
        if not isinstance(self.token, str) or not self.token:
            raise RequestError("Authentication returned no token")
        self.token_expires = token_expiration(self.token)
        if self.shared_pacing:
            supplied=token_data.get("expiresAt")
            if type(supplied) in (int,float) and math.isfinite(supplied) and supplied>=1_000_000_000_000:
                advertised=supplied/1000
                self.token_expires=min(self.token_expires,advertised) if self.token_expires is not None else advertised

    def request(self, endpoint, method="GET", query=None, payload=None):
        if method == "GET" and not self.token:
            self.auth()
        renewed = False
        backoff = 0
        for attempt in range(5):
            remaining_wait = max(0, max(self.ready[endpoint], self.next_request) - time.monotonic())
            quota_wait = max(0, remaining_wait - backoff)
            if max(remaining_wait, backoff) > 900:
                raise RequestError("Server requested a wait exceeding 900 seconds")
            time.sleep(max(remaining_wait, backoff))
            if method == "GET" and not renewed and self.token_expires is not None:
                if self.token_expires <= time.time() + 15:
                    self.auth()
                    if self.shared_pacing:
                        extra = max(0, self.next_request - time.monotonic())
                        time.sleep(extra)
                        quota_wait += extra
            before = time.perf_counter()
            try:
                headers = {"Accept": "application/json", "Content-Type": "application/json"}
                if method == "GET":
                    headers["Authorization"] = "Bearer " + self.token
                response = self.session.request(method, BASE + "/" + endpoint, params=query,
                                                json=payload, headers=headers, timeout=(10, 60),
                                                allow_redirects=False)
                status, size, headers = response.status_code, len(response.content), response.headers
            except requests.RequestException as exc:
                if isinstance(exc, (requests.ConnectionError, requests.Timeout)):
                    status, size, headers = type(exc).__name__, 0, {}
                else:
                    raise RequestError(type(exc).__name__) from None
            latency = time.perf_counter() - before
            reset = headers.get("X-RATELIMIT-RESET")
            limit = headers.get("X-RATELIMIT-LIMIT")
            remaining = headers.get("X-RATELIMIT-REMAINING")
            retry = headers.get("Retry-After")
            now = time.time()
            limited=str(status)=="429" or bool(retry) or remaining in ("0","1")
            if self.shared_pacing and limited:
                self.throttled=True
            delay = self.cooldown(reset, limit, remaining, retry, status, now)
            self.ready[endpoint] = time.monotonic() + delay
            if self.shared_pacing:
                if limited:
                    self.next_request = self.ready[endpoint]
                else:
                    parsed = seconds_until(reset, now)
                    interval = min(self.fallback, delay) if parsed and parsed[1] != "relative_seconds" else self.fallback
                    self.next_request = time.monotonic() + interval
            with self.db:
                self.db.execute("INSERT INTO stats VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", (
                    now, endpoint, method, str(status), latency, size, limit, remaining,
                    reset, retry, attempt, quota_wait, backoff,
                ))
            if status in (200, 204):
                return response
            if status == 401 and method == "GET" and not renewed:
                self.auth()
                renewed = True
                continue
            if status == 429 or isinstance(status, str) or 500 <= status < 600:
                backoff = min(32, 2 ** attempt) + random.random()
                continue
            detail = {400: "check request parameters", 403: "scope or permission denied"}.get(status, "")
            raise RequestError(f"HTTP {status} {detail}".strip())
        raise RequestError(f"Retries exhausted ({status})")


def validate(body, query, status, endpoint=""):
    page = query.get("pageIndex", 1)
    if status == 204:
        return [], (0, 0)
    if (endpoint in {"data/ohlc", "data/corporateActions", "data/securitiesSummary"} and isinstance(body, dict)
            and str(body.get("code")) == "204" and not body.get("data")):
        return [], (0, 0)
    if "pageSize" not in query:
        rows = body.get("data") if isinstance(body, dict) else body
        if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
            raise ValueError("Invalid data")
        return rows, (1, len(rows))
    size = query["pageSize"]
    rows = body["data"]
    if endpoint == "data/ohlc" and "itemsCount" not in body and "pagesCount" not in body:
        if (int(body["pageIndex"]) != page or int(body["pageSize"]) != size or
                not isinstance(rows, list) or len(rows) > size or
                any(not isinstance(row, dict) for row in rows)):
            raise ValueError("OHLC page metadata mismatch")
        return rows, None
    count, pages = int(body["itemsCount"]), int(body["pagesCount"])
    expected = min(size, max(0, count - (page - 1) * size))
    valid_pages = pages == (count + size - 1) // size or count == 0 and pages == 1
    if (int(body["pageIndex"]) != page or int(body["pageSize"]) != size or
            count < 0 or not valid_pages or page > max(1, pages) or
            not isinstance(rows, list) or len(rows) != expected or
            any(not isinstance(row, dict) for row in rows)):
        raise ValueError("Pagination metadata mismatch")
    return rows, (pages, count)


def open_db(path):
    db = sqlite3.connect(path, timeout=30)
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA synchronous=FULL")
    db.executescript("""
        CREATE TABLE IF NOT EXISTS pages (
            endpoint TEXT, query TEXT, status INTEGER, raw BLOB, processing_seconds REAL,
            PRIMARY KEY(endpoint, query)
        );
        CREATE TABLE IF NOT EXISTS stats (
            timestamp REAL, endpoint TEXT, method TEXT, http_status TEXT, latency_seconds REAL,
            response_bytes INTEGER, rate_limit TEXT, rate_remaining TEXT, rate_reset TEXT,
            retry_after TEXT, retry_count INTEGER, quota_sleep REAL, backoff_sleep REAL
        );
        CREATE TABLE IF NOT EXISTS jobs (
            label TEXT PRIMARY KEY, endpoint TEXT, status TEXT, detail TEXT, rows INTEGER
        );
    """)
    return db


def guard_storage():
    import shutil
    return shutil.disk_usage(OUT.resolve()).free


def fetch_job(db, client, endpoint, params, *, lane=OUT, page_limit=12000, on_page=None):
    signature = None
    seen_pages = set()
    total = 0
    initialized = False
    for page in range(1, page_limit + 1):
        query = {**params, "pageIndex": page} if "pageSize" in params else params
        key = encode(query)
        cached = db.execute("SELECT status,raw FROM pages WHERE endpoint=? AND query=?",
                            (endpoint, key)).fetchone()
        if cached:
            status, raw = cached
            raw = gzip.decompress(raw)
        else:
            if guard_storage() <= 10 * 1024 ** 3:
                raise RequestError("Storage floor reached, checkpoint preserved")
            if (lane / "pause.request").exists():
                raise RequestError("Pause requested, checkpoint preserved")
            response = client.request(endpoint, query=query)
            status, raw = response.status_code, response.content
        before = time.perf_counter()
        try:
            body = json.loads(raw) if status != 204 else None
            rows, metadata = validate(body, query, status, endpoint)
        except (ValueError, KeyError, TypeError, AttributeError):
            raise RequestError("Invalid response schema or pagination") from None
        digest = hashlib.sha256(encode(rows).encode()).digest()
        if (initialized and metadata != signature and not (metadata == (0, 0) and signature is None)) or (rows and digest in seen_pages):
            raise RequestError("Dataset pagination changed or repeated a page")
        signature = metadata
        initialized = True
        seen_pages.add(digest)
        if not cached:
            with db:
                compressed = gzip.compress(raw, compresslevel=3)
                db.execute("INSERT INTO pages VALUES (?,?,?,?,?)", (
                    endpoint, key, status, compressed, time.perf_counter() - before,
                ))
                if on_page is not None:
                    on_page(key, rows)
        total += len(rows)
        if (page >= metadata[0] if metadata is not None else len(rows) < query["pageSize"]):
            return total
    raise RequestError("Page safety cap reached")


@contextmanager
def worker_lock(name, wait, *, lane=OUT):
    import msvcrt
    with (lane / name).open("a+b") as lock:
        while True:
            try:
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                break
            except OSError:
                if not wait:
                    raise RequestError("Another worker owns this checkpoint lane") from None
                if (lane / "pause.request").exists():
                    raise RequestError("Pause requested, checkpoint preserved") from None
                time.sleep(5)
        yield
