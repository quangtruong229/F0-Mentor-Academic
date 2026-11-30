"""One bounded, receive-only SSI V3 market data service for the staging workspace."""
import argparse
from collections import Counter
from contextlib import closing
from datetime import datetime, time, timezone
from hashlib import sha256
import json
import logging
import math
from pathlib import Path
import re
import sqlite3
from time import monotonic, sleep

from websockets.exceptions import ConnectionClosed, InvalidStatus, WebSocketException
from websockets.sync.client import connect

from data_acquisition_v4 import campaign, topic14_final as freeze
from data_acquisition_v4.runtime_paths import require_operations
from mvp import final_store as store
from ssi_websocket_v3 import DATA_URL, Status, VN, authorize, error_category, receive_frame, send


def topics(symbols, universe, summary=False, benchmarks=True):
    if not symbols or len(symbols)>8 or not set(symbols)<=set(universe):
        raise ValueError("Subscribe 1 to 8 known symbols")
    result={f"trade.{s}@tick" for s in symbols}
    if benchmarks:
        result.update(f"trade.index.{s}@tick" for s in freeze.INDEX)
    if summary:
        result.update(f"indexsummary.{s}" for s in freeze.INDEX)
    return result


def subscriptions(socket, current, desired):
    for verb,difference in (("unsubscribe",current-desired),("subscribe",desired-current)):
        if difference:
            send(socket,{"method":verb,"channel":"DATA","topics":sorted(difference)})
    return desired


def schema(db):
    db.executescript("""
    PRAGMA journal_mode=WAL;
    PRAGMA synchronous=FULL;
    CREATE TABLE IF NOT EXISTS ticks (digest TEXT PRIMARY KEY,symbol TEXT,event TEXT,received TEXT,
      price REAL,topic TEXT,payload TEXT);
    CREATE INDEX IF NOT EXISTS tick_cache_lookup ON ticks(symbol,event,received);
    CREATE TABLE IF NOT EXISTS connection (id INTEGER PRIMARY KEY CHECK(id=1),state TEXT,updated TEXT);
    CREATE TABLE IF NOT EXISTS attempts (number INTEGER PRIMARY KEY,state TEXT,at TEXT);
    """)


def update(db,status):
    with db:
        db.execute("INSERT OR REPLACE INTO connection VALUES (1,?,?)",(status,datetime.now(timezone.utc).isoformat()))


def valid_number(value, positive=False):
    v=float(value)
    if not math.isfinite(v) or v<0 or positive and v==0:
        raise ValueError("Invalid market feed number")
    return v


def admit(raw, active, received, session, trace=None):
    emit = trace.event if trace else lambda *args, **kwargs: None
    reason = 'ENVELOPE'
    try:
        msg=json.loads(raw)
        if not isinstance(msg,dict):
            emit("MESSAGE_PARSE_FAILED", reason="NOT_OBJECT")
            return None
        emit("MESSAGE_PARSED")
        if str(msg.get("channel","")).upper()!="DATA":
            return None
        if "topic" not in msg:
            return None
        topic=str(msg["topic"]).lower().removesuffix("@tick")
        requested={s.lower().removesuffix("@tick") for s in active}
        observed=topic if topic in requested else "OTHER_DATA_TOPIC"
        if trace:
            trace.topics[observed]+=1
        if topic.startswith("trade."):
            emit("TRADE_MESSAGE_RECOGNIZED", topic=observed)
        if topic not in requested:
            emit("TICK_REJECTED", reason="UNREQUESTED_TOPIC")
            return None
        reason="PAYLOAD_SCHEMA"
        payload=msg["data"]
        symbol=payload["s"]
        if symbol=="VNIND" and topic=="indexsummary.vnindex":
            symbol="VNINDEX"
        if symbol.upper()!=topic.split(".")[-1].upper():
            emit("TICK_REJECTED", reason="SYMBOL_MISMATCH")
            return None
        reason="BAD_TIMESTAMP"
        stamp=payload["t"]
        # The DATA feed also sends the documented wall-clock format with milliseconds.
        pattern="%Y/%m/%d %H:%M:%S.%f" if isinstance(stamp,str) and re.fullmatch(r".+\.[0-9]{3}",stamp) else "%Y/%m/%d %H:%M:%S"
        event=datetime.strptime(stamp,pattern).replace(tzinfo=VN)
        if (event.date()!=session or event>received+store.MAX_EVENT_CLOCK_SKEW or
                not time(9)<=event.time()<=time(15)):
            emit("TICK_REJECTED", reason="EVENT_OUTSIDE_SESSION_OR_FUTURE")
            return None
        reason="BAD_NUMERIC_FIELDS"
        kind=topic.split(".")[0]
        if kind=="indexsummary":
            price=valid_number(payload["v"],True)
            fields={name:valid_number(payload[name]) for name in ("adv","dec","nc","tmv","tmq") if name in payload}
            if any(fields[k]!=int(fields[k]) for k in ("adv","dec","nc") if k in fields):
                emit("TICK_REJECTED", reason="INVALID_VOLUME_OR_COUNT")
                return None
        else:
            price=valid_number(payload["p"],True)
            fields={key:valid_number(payload[key]) for key in ("q","v","o","h","l","a") if key in payload}
            if "si" in payload:
                fields["si"]=payload["si"] if isinstance(payload["si"],str) else ""
            volumes={key:fields[key] for key in ("q","v") if key in fields}
            if any(v!=int(v) for v in volumes.values()) or ("q" in volumes and "v" in volumes and volumes["q"]>volumes["v"]):
                emit("TICK_REJECTED", reason="INVALID_VOLUME_OR_COUNT")
                return None
            if not topic.startswith("trade.index.") and fields["q"]<=0:
                emit("TICK_REJECTED", reason="INVALID_VOLUME_OR_COUNT")
                return None
        text=campaign.encode(dict(symbol=symbol,price=price,topic=topic,event=event.isoformat(),fields=fields))
        emit("TICK_VALIDATED", topic=observed)
        return sha256(text.encode()).hexdigest(),symbol,event.isoformat(),received.isoformat(),price,topic,text
    except (AttributeError,KeyError,ValueError,TypeError,OverflowError,UnicodeError):
        emit("MESSAGE_PARSE_FAILED" if reason in {"ENVELOPE","PAYLOAD_SCHEMA"} else "TICK_REJECTED", reason=reason)
        return None


def persist(db, sample):
    with db:
        cursor=db.execute("INSERT OR IGNORE INTO ticks VALUES (?,?,?,?,?,?,?)",sample)
    return cursor.rowcount==1


def trading_hours(stamp):
    return time(9)<=stamp.time()<=time(11,30) or time(13)<=stamp.time()<=time(14,45)


class Diagnostic:
    """Bounded evidence. No server text, raw payload values, or credentials are retained."""
    def __init__(self):
        self.counts=Counter()
        self.topics=Counter()
        self.reasons=Counter()
        self.recent=[]
        self.samples=[]
        self.inserted=Counter()

    def event(self, name, **detail):
        self.counts[name]+=1
        if detail.get("reason"):
            self.reasons[detail["reason"]]+=1
        if name not in {"RAW_MESSAGE_RECEIVED","MESSAGE_PARSED","TRADE_MESSAGE_RECOGNIZED","TICK_VALIDATED","TICK_PERSISTED","TICK_REJECTED"}:
            self.recent.append(dict(at=datetime.now(VN).isoformat(),event=name,**detail))
            del self.recent[:-48]

    def frame(self, raw, active):
        self.event("RAW_MESSAGE_RECEIVED")
        if len(self.samples)>=8:
            return
        try:
            msg=json.loads(raw)
        except (ValueError,UnicodeError):
            msg=None
        if not isinstance(msg,dict):
            sample={"type":"NON_OBJECT","size":len(raw)}
        else:
            payload=msg.get("data")
            allowed={"channel","method","data","status","code","topic","time","type","msg","message"}
            fields={"s","t","p","q","v","a","si","o","h","l","st","adv","dec","nc"}
            topic=str(msg.get("topic","")).lower().removesuffix("@tick")
            sample={"keys":sorted(allowed & msg.keys()),"data_fields":sorted(fields & payload.keys()) if isinstance(payload,dict) else [],
                    "topic":topic if topic in {t.lower().removesuffix("@tick") for t in active} else None}
            if sample["topic"] and isinstance(payload,dict) and "t" in payload:
                stamp=payload["t"]
                sample["timestamp_shape"]=(re.sub(r"[0-9]", "#", stamp)
                    if isinstance(stamp,str) and re.fullmatch(r"[0-9TtZz :/+.\-]{1,40}",stamp)
                    else type(stamp).__name__)
        if sample not in self.samples:
            self.samples.append(sample)

    def outcome(self):
        n=self.counts
        if self.inserted:
            return "LIVE_TICK_OBSERVED"
        if n["TICK_PERSIST_FAILED"]:
            return "F_PERSISTENCE"
        if n["TICK_REJECTED"]:
            return "E_VALIDATION"
        if n["TRADE_MESSAGE_RECOGNIZED"] and n["MESSAGE_PARSE_FAILED"]:
            return "D_PARSE"
        if n["SUBSCRIBE_REJECTED"]:
            return "B_SUBSCRIPTION"
        if not n["WS_CONNECTED"] and n["WS_CONNECT_FAILED"]:
            return "A_CONNECT"
        if n["HEARTBEAT_RECEIVED"] and not n["TRADE_MESSAGE_RECOGNIZED"] and not n["MESSAGE_PARSE_FAILED"]:
            return "C_HEARTBEAT_NO_TRADE"
        return "G_INSUFFICIENT_EVIDENCE"

    def result(self):
        return dict(classification=self.outcome(), counts=dict(self.counts), topics=dict(self.topics),
                    reasons=dict(self.reasons), persisted_by_symbol=dict(self.inserted),
                    events=self.recent, structural_samples=self.samples)


def run(initial, watch, seconds, env, index_summary=False, *, snapshot=None, lane=None, db_path=None,
        stop=None, benchmarks=True, diagnostic=False, on_demand=False, cooldown=5, lock_factory=None, rate_limit_cooldown=0):
    require_operations()
    snapshot=snapshot or store.load_snapshot()
    lane=lane or freeze.OUT
    db_path=db_path or store.LIVE
    stop=stop or (lambda:False)
    if not 1<=seconds<=1800:
        raise ValueError("Duration must be 1 to 1800 seconds")
    started=datetime.now(VN)
    day=started.date()
    if day.weekday()>=5:
        raise ValueError("Use a confirmed trading day")
    if not trading_hours(datetime.now(VN)):
        raise ValueError("LIVE_ACCEPTANCE_PENDING: outside regular market hours")
    trace=Diagnostic() if diagnostic else None
    emit=trace.event if trace else lambda *args, **kwargs: None
    deadline=monotonic()+seconds
    log=logging.Logger("topic14_market_data",level=logging.CRITICAL+1)
    log.addHandler(logging.NullHandler())
    with (lock_factory or campaign.worker_lock)("live.lock",False,lane=lane),closing(sqlite3.connect(db_path,timeout=3)) as db:
        schema(db)
        record=lambda state: db.execute("INSERT INTO attempts(state,at) VALUES (?,?)",(state,datetime.now(VN).isoformat()))
        if on_demand:
            if len(initial)!=1 or watch or benchmarks or index_summary:
                raise ValueError("An on-demand request must target one ticker")
            if rate_limit_cooldown:
                limited=db.execute("SELECT at FROM attempts WHERE state='RATE_LIMITED' ORDER BY number DESC LIMIT 1").fetchone()
                if limited and (started-datetime.fromisoformat(limited[0])).total_seconds()<rate_limit_cooldown:
                    return {"state":"RATE_LIMITED"}
            previous=db.execute("""SELECT at FROM attempts WHERE state IN ('ON_DEMAND_STARTED','ON_DEMAND_FINISHED')
                                    ORDER BY number DESC LIMIT 1""").fetchone()
            if previous and (started-datetime.fromisoformat(previous[0])).total_seconds()<cooldown:
                return {"state":"COOLDOWN"}
            with db:
                record("ON_DEMAND_STARTED")
        token=None
        refresh=0
        final="NO_VERIFIED_TICK"
        for attempt in range(1 if diagnostic or on_demand else 5):
            if monotonic()>=deadline or stop() or not trading_hours(datetime.now(VN)):
                break
            if token is None:
                auth=Status()
                emit("AUTH_REQUESTED")
                token=authorize(env,auth)
                emit("AUTHORIZED" if token else "AUTH_FAILED", http=auth.auth_http, reason=auth.problem)
                with db:
                    record("AUTHORIZED" if token else auth.problem or "AUTH_FAILED")
                if not token:
                    final=auth.problem or "AUTH_FAILED"
                    break
            if on_demand and (monotonic()>=deadline or not trading_hours(datetime.now(VN))):
                break
            state=Status()
            opened=False
            emit("WS_CONNECTING")
            try:
                open_timeout=min(12,max(.05,deadline-monotonic())) if on_demand else 12
                with connect(DATA_URL,additional_headers={"Authorization":f"Bearer {token}"},open_timeout=open_timeout,
                             close_timeout=1 if on_demand else 3,logger=log) as socket:
                    opened=True
                    emit("WS_CONNECTED", http=101)
                    if diagnostic:
                        deadline=monotonic()+seconds
                    final="NO_VERIFIED_TICK"
                    selected=topics(initial,snapshot.symbols,index_summary,benchmarks)
                    active=subscriptions(socket,set(),selected)
                    emit("SUBSCRIBE_SENT", topics=sorted(active))
                    if diagnostic:
                        send(socket,{"method":"LIST_SUBSCRIPTION"})
                        emit("LIST_SUBSCRIPTION_SENT")
                    update(db,"CONNECTED")
                    last=monotonic()
                    selection_check=0
                    while monotonic()<deadline and not stop() and trading_hours(datetime.now(VN)):
                        if watch and watch.exists() and monotonic()-selection_check>=5:
                            selection_check=monotonic()
                            try:
                                requested=watch.read_text(encoding="utf-8").strip().split(",")
                                desired=topics(requested,snapshot.symbols,index_summary,benchmarks)
                            except (OSError,ValueError):
                                desired=active
                            if active!=desired:
                                active=subscriptions(socket,active,desired)
                                state.ack="NOT_OBSERVED"
                                emit("SUBSCRIBE_SENT", topics=sorted(active))
                        try:
                            raw=socket.recv(timeout=min(1,max(.01,deadline-monotonic())) if on_demand else 1)
                        except TimeoutError:
                            if not diagnostic and monotonic()-last>=90:
                                break
                            continue
                        last=monotonic()
                        now=datetime.now(timezone.utc)
                        previous_ack,previous_pings=state.ack,state.pings
                        if trace:
                            trace.frame(raw,active)
                        receive_frame(socket,raw,state)
                        if state.pings>previous_pings:
                            emit("HEARTBEAT_RECEIVED")
                        if state.ack!=previous_ack:
                            emit("SUBSCRIBE_ACK" if state.ack=="ACCEPTED" else "SUBSCRIBE_REJECTED",
                                 code=state.server_code)
                        if state.problem:
                            final=state.problem
                            break
                        sample=admit(raw,active,now,day,trace)
                        if on_demand and sample and datetime.fromisoformat(sample[2])<started:
                            continue
                        if sample:
                            try:
                                inserted=persist(db,sample)
                            except sqlite3.Error:
                                emit("TICK_PERSIST_FAILED", reason="SQLITE_WRITE_FAILED")
                                final="PERSISTENCE_FAILED"
                                break
                            if inserted:
                                final="TICK_PERSISTED"
                                emit("TICK_PERSISTED")
                                if trace:
                                    trace.inserted[sample[1]]+=1
                                if on_demand:
                                    break
                            else:
                                emit("TICK_DUPLICATE")
                        if sample or state.ack=="ACCEPTED":
                            update(db,"SUBSCRIBED")
                    subscriptions(socket,active,set())
                emit("WS_CLOSED", code=socket.close_code, reason="CLIENT_WINDOW_END" if final!="PERSISTENCE_FAILED" else final)
            except InvalidStatus as exc:
                final=error_category(exc.response.status_code,None)
                emit("WS_CONNECT_FAILED", http=exc.response.status_code, reason=final)
            except ConnectionClosed as exc:
                code=exc.rcvd.code if exc.rcvd else None
                # A server free-text close reason can contain account details or tokens.
                emit("WS_CLOSED", code=code, reason="SERVER_REASON_REDACTED" if exc.rcvd and exc.rcvd.reason else "NO_REASON")
                final=({4001:"AUTH_REJECTED",4401:"AUTH_REJECTED",4003:"ACCESS_DENIED",4403:"ACCESS_DENIED",
                        1008:"ACCESS_DENIED",4429:"RATE_LIMITED"}).get(
                            code,"TICK_PERSISTED" if final=="TICK_PERSISTED" else "DISCONNECTED")
            except (WebSocketException,TimeoutError,OSError):
                emit("WS_CLOSED" if opened else "WS_CONNECT_FAILED", reason="TRANSPORT_ERROR")
                final=final if final=="TICK_PERSISTED" else "DISCONNECTED"
            update(db,final)
            with db:
                record(final)
            if final=="AUTH_REJECTED" and refresh==0:
                refresh+=1
                token=None
            elif final in {"AUTH_REJECTED","ACCESS_DENIED","RATE_LIMITED"}:
                break
            if not on_demand and monotonic()<deadline and not stop():
                sleep(min(2**attempt,max(0,deadline-monotonic())))
        update(db,final)
        if on_demand:
            with db:
                record("ON_DEMAND_FINISHED")
        return {**({"diagnostic":trace.result()} if trace else {}),"state":final,"day":day.isoformat(),"persisted_today":db.execute(
            "SELECT count(*) FROM ticks WHERE substr(event,1,10)=?",(day.isoformat(),)).fetchone()[0]}
