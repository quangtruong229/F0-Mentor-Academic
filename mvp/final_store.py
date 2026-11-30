"""Read-only consumer for the versioned freeze and its separate EOD overlay."""
from contextlib import closing
from datetime import date, datetime, time, timedelta
import json
from pathlib import Path
import sqlite3
from typing import NamedTuple

from data_acquisition_v4 import hose_audit as audit, topic14_final as freeze
from mvp import final_analysis as engine

EOD = freeze.OUT/"incremental.sqlite3"
LIVE = freeze.OUT/"live.sqlite3"
MAX_EVENT_CLOCK_SKEW = timedelta(seconds=2)


class Snapshot(NamedTuple):
    version: str
    cutoff: str
    symbols: tuple[str, ...]


def load_snapshot():
    report=json.loads(freeze.MANIFEST.read_bytes())
    if freeze.digest(freeze.DB)!=report["db_sha256"]:
        raise ValueError("Freeze digest mismatch")
    with closing(audit.readonly(freeze.DB)) as db:
        version=db.execute("SELECT value FROM metadata WHERE key='version'").fetchone()[0]
        if version!=report["version"]:
            raise ValueError("Freeze version mismatch")
        return Snapshot(version,report["end"],tuple(s for s, in db.execute("SELECT symbol FROM symbols ORDER BY symbol")))


def optional_db(path):
    return sqlite3.connect(path.as_uri()+"?mode=ro",uri=True,timeout=2)


def last_eod(snapshot):
    if EOD.is_file():
        try:
            with closing(optional_db(EOD)) as db:
                row=db.execute("SELECT max(date) FROM market_records WHERE parent_version=?",(snapshot.version,)).fetchone()
                return row[0] or snapshot.cutoff
        except sqlite3.Error:
            pass
    return snapshot.cutoff


def read_packet(snapshot,symbol,asof=None,method=None):
    asof=asof or snapshot.cutoff
    if date.fromisoformat(asof).isoformat()!=asof or asof<freeze.START or symbol not in snapshot.symbols:
        raise ValueError("Unsupported analysis selection")
    if asof>snapshot.cutoff:
        if not EOD.exists():
            raise ValueError("Updated session unavailable")
        with closing(optional_db(EOD)) as db:
            row=db.execute("SELECT packet FROM packet_records WHERE parent_version=? AND date=? AND symbol=?",
                           (snapshot.version,asof,symbol)).fetchone()
            if not row:
                raise ValueError("Updated symbol/session unavailable")
            item=json.loads(row[0])
    else:
        with closing(audit.readonly(freeze.DB)) as db:
            found=db.execute("SELECT json FROM packets WHERE symbol=? AND date=?",(symbol,asof)).fetchone()
            if found:
                item=json.loads(found[0])
            else:
                item=historical(db,snapshot,symbol,asof)
    overview=read_overview(snapshot,asof)
    if overview:
        item["market_breadth_context"]={key:overview["metrics"][key] for key in ("above_sma_50","advance","decline")}
    if method:
        if method not in engine.OBV_METHODS:
            raise ValueError("Invalid OBV method")
        if item["obv"]:
            item["obv"]={"mode":"SELECTED_METHOD","evidence_family":"OBV",
                         "methods":{method:item["obv"]["methods"][method]}}
        if method!="SLOPE":
            item["conflicts"]=[key for key in item["conflicts"] if key!="TREND_OBV"]
    return item


def history_parts(db,symbol,asof):
    start,scope=db.execute("SELECT start,venue FROM symbols WHERE symbol=?",(symbol,)).fetchone()
    rows=db.execute("SELECT date,open,high,low,close,volume FROM bars WHERE symbol=? AND date<=? ORDER BY date",
                    (symbol,asof)).fetchall()
    states=db.execute("SELECT date,status FROM session_status WHERE symbol=? AND date<=? ORDER BY date",
                      (symbol,asof)).fetchall()
    return start,scope,rows,states


def historical(db,snapshot,symbol,asof):
    start,scope,rows,states=history_parts(db,symbol,asof)
    calendar=[d for d, in db.execute("SELECT date FROM calendar ORDER BY date")]
    benchmark={i:{d:c for d,c in db.execute("SELECT date,close FROM indices WHERE symbol=? AND date<=?",(i,asof))}
               for i in freeze.INDEX}
    item=freeze.make_packet(symbol,engine.frame(rows),calendar,states,asof,snapshot.version,scope,start,benchmark)
    item["evaluation_session_status"]=dict(states).get(asof,"MARKET_CLOSED_OR_UNVERIFIED")
    jump=db.execute("SELECT date,prior,missing,change FROM jumps WHERE symbol=? AND date<=? ORDER BY date DESC LIMIT 1",
                    (symbol,asof)).fetchone()
    if jump:
        item["price_discontinuity"]=dict(zip(("date","previous","missing","change"),jump))
        item["limitations"].append("PRICE_DISCONTINUITY_OBSERVED")
    return item


def read_overview(snapshot,asof=None):
    asof=asof or snapshot.cutoff
    if asof>snapshot.cutoff and EOD.is_file():
        with closing(optional_db(EOD)) as db:
            row=db.execute("SELECT json FROM market_records WHERE parent_version=? AND date=?",(snapshot.version,asof)).fetchone()
    else:
        with closing(audit.readonly(freeze.DB)) as db:
            row=db.execute("SELECT json FROM market WHERE date=?",(asof,)).fetchone()
    return json.loads(row[0]) if row else None


def chart_rows(snapshot,symbol,asof,limit=120):
    with closing(audit.readonly(freeze.DB)) as db:
        found=db.execute("""SELECT date,close,volume FROM bars WHERE symbol=? AND date<=?
                           ORDER BY date DESC LIMIT ?""",(symbol,asof,limit)).fetchall()
    if asof>snapshot.cutoff and EOD.exists():
        with closing(optional_db(EOD)) as db:
            found+=db.execute("""SELECT date,close,volume FROM additions WHERE parent_version=?
                     AND symbol=? AND date<=? AND kind='stock' ORDER BY date""",(snapshot.version,symbol,asof)).fetchall()
    return sorted(found)[-limit:]


def live_context(symbol, now=None, path=LIVE):
    from ssi_websocket_v3 import VN
    now=now or datetime.now(VN)
    unavailable={"status":"UNAVAILABLE","source":"SSI_FASTCONNECT_V3_WS_DATA","comparison_status":"BASIS_UNVERIFIED"}
    if not path.exists():
        return unavailable
    try:
        with closing(optional_db(path)) as db:
            row=db.execute("""SELECT event,received,price,topic FROM ticks WHERE symbol=? AND topic NOT LIKE 'indexsummary.%'
                              ORDER BY event DESC,received DESC LIMIT 1""",(symbol,)).fetchone()
            link=db.execute("SELECT state,updated FROM connection WHERE id=1").fetchone()
            payload={}
            if row:
                payload_row=db.execute("SELECT payload FROM ticks WHERE symbol=? AND event=? ORDER BY received DESC LIMIT 1",
                                       (symbol,row[0])).fetchone()
                if payload_row and payload_row[0]:
                    payload=json.loads(payload_row[0])
    except (sqlite3.Error, json.JSONDecodeError, UnicodeError):
        return {**unavailable,"connection":"CACHE_UNAVAILABLE"}
    if not row:
        return {**unavailable,"connection":link[0] if link else "UNAVAILABLE"}
    event,received,price,topic=row
    trade=datetime.fromisoformat(event)
    real=now.astimezone(VN)
    age=(real-trade).total_seconds()
    if age < -MAX_EVENT_CLOCK_SKEW.total_seconds():
        return {**unavailable,"connection":"TIMESTAMP_INVALID"}
    age=max(age,0)
    updated=datetime.fromisoformat(link[1]) if link else None
    active=link and link[0]=="SUBSCRIBED" and updated and 0<=(real-updated).total_seconds()<=120
    regular=time(9)<=real.time()<=time(11,30) or time(13)<=real.time()<=time(14,45)
    state=("LAST_KNOWN_PRICE" if trade.date()!=real.date() or not regular or not active else
           "DELAYED" if age>120 else "REALTIME")
    delay=(datetime.fromisoformat(received)-trade).total_seconds()
    return {**unavailable,"status":state,"event_at":event,"received_at":received,"price":float(price),
            "topic":topic,"fields":payload.get("fields",{}),"symbol":symbol,"latency_seconds":delay,
            "connection":link[0] if link else "UNAVAILABLE"}


def with_live(packet,live):
    return {**packet,"live":live,"live_timestamp":live.get("event_at")}

