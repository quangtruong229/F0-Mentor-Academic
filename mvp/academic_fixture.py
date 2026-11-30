"""Deterministic academic data built independently of all provider datasets."""
from contextlib import closing
from datetime import date, timedelta
from functools import lru_cache
import json
from math import sin
from pathlib import Path
import sqlite3

from data_acquisition_v4 import hose_audit, topic14_refinement as freeze
from mvp import final_store

REVISION="academic-synthetic-v1"
START=date(2025,1,6)
SYMBOLS=("QXA","QXB","QXC","QXD","QXE")


def prices(i, lane):
    close=round((110+17*lane)+(.21-.10*lane)*i+8*sin(i/(8+lane))+3*sin(i/3+lane),4)
    opening=round(close+1.4*sin(i/4+lane),4)
    volume=2000+200*lane+(i*137+lane*53)%1900
    return opening,max(opening,close)+1.2,min(opening,close)-1.1,close,volume,round(close*volume,2)


def build(folder):
    folder=Path(folder)
    db_path=folder/"analytical.sqlite3"
    days=[(START+timedelta(days=d)).isoformat() for d in range(396) if (START+timedelta(days=d)).weekday()<5]
    end=days[-1]
    snapshot=final_store.Snapshot(REVISION,end,SYMBOLS)
    with closing(sqlite3.connect(db_path)) as db, db:
        db.executescript("""
            CREATE TABLE metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL);
            CREATE TABLE symbols(symbol TEXT PRIMARY KEY,start TEXT,venue TEXT);
            CREATE TABLE calendar(date TEXT PRIMARY KEY);
            CREATE TABLE bars(symbol TEXT,date TEXT,open REAL,high REAL,low REAL,close REAL,volume INTEGER,value REAL,
                PRIMARY KEY(symbol,date));
            CREATE TABLE session_status(symbol TEXT,date TEXT,status TEXT,PRIMARY KEY(symbol,date));
            CREATE TABLE indices(symbol TEXT,date TEXT,close REAL,PRIMARY KEY(symbol,date));
            CREATE TABLE repair_registry(symbol TEXT,date TEXT,status TEXT);
            CREATE TABLE jumps(symbol TEXT,date TEXT,prior TEXT,missing INTEGER,change REAL);
            CREATE TABLE market(date TEXT PRIMARY KEY,json TEXT);
            CREATE TABLE packets(symbol TEXT,date TEXT,json TEXT,PRIMARY KEY(symbol,date));
        """)
        db.executemany("INSERT INTO metadata VALUES (?,?)",
                       (("version",REVISION),("start",days[0]),("end",end),("source","SYNTHETIC")))
        db.executemany("INSERT INTO calendar VALUES (?)",((d,) for d in days))
        db.executemany("INSERT INTO symbols VALUES (?,?,'VERIFIED_HOSE_SCOPE')",((s,days[0]) for s in SYMBOLS))
        for lane,symbol in enumerate(SYMBOLS):
            db.executemany("INSERT INTO bars VALUES (?,?,?,?,?,?,?,?)",
                           ((symbol,d,*prices(i,lane)) for i,d in enumerate(days) if not (symbol=="QXE" and d==end)))
            db.executemany("INSERT INTO session_status VALUES (?,?,?)",
                           ((symbol,d,"MISSING_UNEXPLAINED" if symbol=="QXE" and d==end else "TRADED_VALID") for d in days))
        for lane,index in enumerate(freeze.v1.INDEX,5):
            db.executemany("INSERT INTO indices VALUES (?,?,?)",((index,d,prices(i,lane)[3]) for i,d in enumerate(days)))
        assert db.execute("PRAGMA quick_check").fetchone()==("ok",)
        for symbol in SYMBOLS:
            raw=freeze.enriched(db,snapshot,symbol,end,days)
            db.execute("INSERT INTO packets VALUES (?,?,?)",(symbol,end,json.dumps(raw,allow_nan=False)))
    manifest=dict(version=REVISION,start=days[0],end=end,db_sha256=freeze.v1.digest(db_path),source="INDEPENDENT_SYNTHETIC")
    (folder/"manifest.json").write_text(json.dumps(manifest,indent=2),encoding="utf-8")
    return snapshot


@lru_cache(maxsize=24)
def cached_overview(path,snapshot,asof):
    with closing(hose_audit.readonly(path)) as db:
        return overview(db,snapshot,asof)


def overview(db,snapshot,asof):
    days=[d for d, in db.execute("SELECT date FROM calendar WHERE date<=? ORDER BY date",(asof,))]
    if not days or days[-1]!=asof:
        return None
    packets=[freeze.enriched(db,snapshot,symbol,asof,days) for symbol in SYMBOLS]
    indices={}
    moves={}
    if len(days)>1:
        for p in packets:
            values=dict(db.execute("SELECT date,close FROM bars WHERE symbol=? AND date IN (?,?)",(p["symbol"],*days[-2:])))
            if asof in values:
                moves[p["symbol"]]=values[asof]/values[days[-2]]-1 if days[-2] in values else "INVALID_BASELINE"
    for index in freeze.v1.INDEX:
        values=dict(db.execute("SELECT date,close FROM indices WHERE symbol=? AND date<=? ORDER BY date",(index,asof)))
        indices[index]=dict(date=asof,close=values[asof],
            change=values[asof]/values[days[-2]]-1 if len(days)>1 else None,
            indicators=freeze.v1.index_indicators(values),atr=None)
    return freeze.market(packets,asof,indices,moves)
