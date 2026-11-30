"""Bounded, receive-only SSI FastConnect V3 DATA WebSocket probe."""
import argparse
from dataclasses import dataclass, field
from datetime import datetime, time as clock_time
import hmac
import json
import logging
import os
from pathlib import Path
import re
from time import monotonic
from zoneinfo import ZoneInfo

from dotenv import dotenv_values
import requests
from websockets.exceptions import ConnectionClosed, InvalidStatus, WebSocketException
from websockets.sync.client import connect

ROOT = Path(__file__).resolve().parent
AUTH_URL = "https://api.ssi.com.vn/api/v3/auth/token"
DATA_URL = "wss://stream.ssi.com.vn/ws/v3"
TOPICS = ("trade.FPT", "trade.HPG")
VN = ZoneInfo("Asia/Ho_Chi_Minh")


def numeric_code(value):
    text = str(value)
    return text if re.fullmatch(r"[0-9]{3,6}", text) else None


def error_category(code, message):
    text = str(message).casefold()
    if str(code).startswith("403") or any(word in text for word in ("denied", "scope", "forbidden", "permission")):
        return "ACCESS_DENIED"
    if str(code).startswith("401") or any(word in text for word in ("unauthorized", "invalid token", "token expired")):
        return "AUTH_REJECTED"
    if str(code).startswith("429"):
        return "RATE_LIMITED"
    return "SERVER_REJECTED"


def credentials(path):
    values = dotenv_values(path, interpolate=False) if path is not None else {}

    def value(name):
        return (os.environ.get(name, values.get(name)) or "").strip()

    key, secret = value("SSI_WS_API_KEY"), value("SSI_WS_API_SECRET")
    rest_key = value("SSI_API_KEY")
    duplicate = bool(key and rest_key and hmac.compare_digest(key.encode(), rest_key.encode()))
    return key, secret, duplicate


@dataclass
class Status:
    started: datetime = field(default_factory=lambda: datetime.now(VN))
    key_present: bool = False
    secret_present: bool = False
    auth_http: int | None = None
    auth_code: str | None = None
    token_issued: bool = False
    ws_http: int | None = None
    upgraded: bool = False
    server_connected_frame: bool = False
    sent: bool = False
    ack: str = "NOT_OBSERVED"
    list_reply: bool = False
    listed: set = field(default_factory=set)
    trades: dict = field(default_factory=lambda: dict.fromkeys(TOPICS, 0))
    pings: int = 0
    server_code: str | None = None
    close_code: int | None = None
    problem: str | None = None

    @property
    def schedule(self):
        local = self.started.time()
        open_hours = clock_time(9) <= local < clock_time(11, 30) or clock_time(13) <= local < clock_time(14, 45)
        return "IN_REGULAR_HOURS" if self.started.weekday() < 5 and open_hours else "OUTSIDE_REGULAR_HOURS"

    @property
    def confirmed(self):
        return self.ack == "ACCEPTED" or all(topic in self.listed or self.trades[topic] for topic in TOPICS)


def send(socket, frame):
    socket.send(json.dumps(frame, separators=(",", ":")))


def receive_frame(socket, raw, status):
    try:
        msg = json.loads(raw)
    except (ValueError, UnicodeError):
        return
    if not isinstance(msg, dict):
        return
    channel = str(msg.get("channel", "")).upper()
    method = str(msg.get("method", "")).casefold()
    topic = str(msg.get("topic", "")).upper()
    if channel == "HEARTBEAT" and method == "ping":
        send(socket, {"method": "PONG", "channel": "HEARTBEAT", "time": msg.get("time")})
        status.pings += 1
        return
    if method == "connect" or msg.get("type") == "connect":
        status.server_connected_frame = True
    if channel == "DATA" and method == "subscribe" and "status" in msg and not topic:
        result = str(msg["status"]).casefold()
        if result in {"ok", "success", "true", "200", "200000"}:
            status.ack = "ACCEPTED"
        elif result in {"error", "failed", "denied", "false"}:
            status.ack = "REJECTED"
            status.server_code = numeric_code(msg.get("code"))
            status.problem = error_category(status.server_code, msg.get("message", msg.get("msg")))
        return
    if "code" in msg and not channel and ("msg" in msg or "message" in msg):
        status.server_code = numeric_code(msg.get("code"))
        if status.server_code and status.server_code.startswith(("4", "5")):
            status.problem = error_category(status.server_code, msg.get("msg", msg.get("message")))
        return
    if not topic and not channel and "data" in msg:
        entries = msg["data"]
        if isinstance(entries, str):
            entries = entries.split(";")
        if isinstance(entries, list):
            status.list_reply = True
            exact = {str(entry).strip().upper().removesuffix("@TICK") for entry in entries}
            status.listed.update(t for t in TOPICS if t.upper() in exact)
        return
    if channel == "DATA" and topic.removesuffix("@TICK") in {t.upper() for t in TOPICS}:
        payload = msg.get("data")
        for requested in TOPICS:
            if topic.removesuffix("@TICK") == requested.upper() and isinstance(payload, dict):
                if str(payload.get("s", "")).upper() == requested.split(".")[1] and "p" in payload and "q" in payload:
                    status.trades[requested] += 1


def authorize(env_path, status):
    key, secret, duplicate = credentials(env_path)
    status.key_present, status.secret_present = bool(key), bool(secret)
    if not (key and secret):
        status.problem = "MISSING_WS_CREDENTIALS"
        return None
    if duplicate:
        status.problem = "KEY_MATCHES_REST"
        return None
    try:
        with requests.Session() as session:
            response = session.post(AUTH_URL, json={"apiKey": key, "apiSecret": secret},
                                    timeout=(8, 12), allow_redirects=False)
        status.auth_http = response.status_code
        try:
            body = response.json()
        except ValueError:
            body = {}
        if not isinstance(body, dict):
            body = {}
        status.auth_code = numeric_code(body.get("code"))
        token = body.get("accessToken")
        if not token and isinstance(body.get("data"), dict):
            token = body["data"].get("accessToken")
        if response.status_code != 200 or not isinstance(token, str) or not token:
            status.problem = error_category(status.auth_code or status.auth_http,
                                            body.get("msg", body.get("message")))
            return None
        status.token_issued = True
    except requests.RequestException:
        status.problem = "AUTH_NETWORK_ERROR"
        return None
    return token


def probe(seconds, env_path):
    status = Status()
    token = authorize(env_path, status)
    if token is None:
        return status

    ws_log = logging.Logger("ssi_ws_private", level=logging.CRITICAL + 1)
    ws_log.addHandler(logging.NullHandler())
    try:
        with connect(DATA_URL, additional_headers={"Authorization": f"Bearer {token}"},
                     open_timeout=12, close_timeout=2, logger=ws_log) as socket:
            status.upgraded, status.ws_http = True, 101
            send(socket, {"method": "subscribe", "channel": "DATA", "topics": list(TOPICS)})
            status.sent = True
            deadline = monotonic() + seconds
            verify_at = monotonic() + 2
            list_sent = False
            while not status.problem:
                now = monotonic()
                if now >= deadline:
                    break
                if not list_sent and (status.ack == "ACCEPTED" or now >= verify_at):
                    send(socket, {"method": "list_subscription"})
                    list_sent = True
                next_check = deadline if list_sent else min(deadline, verify_at)
                try:
                    receive_frame(socket, socket.recv(timeout=max(0.05, next_check-now)), status)
                except TimeoutError:
                    continue
    except InvalidStatus as error:
        status.ws_http = error.response.status_code
        status.problem = error_category(status.ws_http, None)
    except ConnectionClosed as error:
        status.close_code = error.rcvd.code if error.rcvd else None
        if not status.problem:
            status.problem = "WS_CLOSED_EARLY"
    except (OSError, TimeoutError, WebSocketException):
        status.problem = "WS_TRANSPORT_ERROR"
    return status
