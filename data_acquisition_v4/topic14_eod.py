"""SSI EOD query normalization, pagination and admitted row validation."""
from contextlib import closing
from datetime import date
import gzip
from hashlib import sha256
import json

from data_acquisition_v4 import campaign, hose_audit as audit, hose_pilot as pilot


INDEX_ROUTE="data/ohlc"


SUMMARY="data/securitiesSummary"


OFFICIAL=("hsx.vn","hnx.vn","vnx.vn","vsdc.vn","ssc.gov.vn")


VN=pilot.VN


def schema(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS eod_sessions (parent_version TEXT,date TEXT,receipt TEXT,PRIMARY KEY(parent_version,date));
    CREATE TABLE IF NOT EXISTS additions (parent_version TEXT,symbol TEXT,date TEXT,kind TEXT,
      open TEXT,high TEXT,low TEXT,close TEXT,volume TEXT,value TEXT,source_sha256 TEXT,
      PRIMARY KEY(parent_version,symbol,date));
    CREATE TABLE IF NOT EXISTS packet_records (parent_version TEXT,symbol TEXT,date TEXT,packet TEXT,
      PRIMARY KEY(parent_version,symbol,date));
    CREATE TABLE IF NOT EXISTS eod_anomalies (parent_version TEXT,symbol TEXT,date TEXT,status TEXT,
      PRIMARY KEY(parent_version,symbol,date));
    CREATE TABLE IF NOT EXISTS market_records (parent_version TEXT,date TEXT,json TEXT,PRIMARY KEY(parent_version,date));
    """)


def daily_query(endpoint, selector, day):
    as_day=date.fromisoformat(day)
    return {**selector,**campaign.date_query(as_day,as_day,endpoint==INDEX_ROUTE),"pageSize":250,"pageIndex":1}


def window_query(endpoint,selector,days,page=1,size=250):
    first,last=map(date.fromisoformat,(days[0],days[-1]))
    return {**selector,**campaign.date_query(first,last,endpoint==INDEX_ROUTE),"pageSize":size,"pageIndex":page}


def admitted_row(endpoint,selector,day,row,proof):
    as_day=date.fromisoformat(day)
    if row.get("symbol")!=selector["symbol"] or pilot.market_day(row["tradingDate"][:10])!=as_day:
        raise ValueError("SSI returned wrong EOD symbol/session")
    if endpoint==INDEX_ROUTE:
        close=audit.number(row["close"])
        if close is None or close<=0:
            raise ValueError("Invalid benchmark close")
        return None,None,None,str(close),None,None,proof
    bar=pilot.bar(row,selector["symbol"],{as_day})
    return (*[str(bar[k]) if bar[k] is not None else None for k in ("open","high","low","close","volume","value")],proof)


def fetch_window(db,client,endpoint,selector,days,*,size=250):
    """Validate page membership and preserve the original bytes for explicit date-keyed staging."""
    result={}
    proofs=[]
    expected=set(days)
    previous_meta=None
    for page in range(1,(len(days)+size-1)//size+2):
        params=window_query(endpoint,selector,days,page,size)
        query=campaign.encode(params)
        cached=db.execute("SELECT status,raw FROM pages WHERE endpoint=? AND query=?",(endpoint,query)).fetchone()
        if cached:
            status,raw=cached[0],gzip.decompress(cached[1])
        else:
            response=client.request(endpoint,query=params)
            status,raw=response.status_code,response.content
        rows,meta=campaign.validate(json.loads(raw) if status==200 else None,params,status,endpoint)
        if meta is not None and meta[1]>len(days) or previous_meta is not None and meta!=previous_meta:
            raise ValueError("Inconsistent EOD window pagination")
        previous_meta=meta
        digest=sha256(raw).hexdigest()
        proof=dict(source_endpoint=endpoint,sha256=digest,query=params,http_status=status,archived=bool(cached))
        for row in rows:
            day=pilot.market_day(row["tradingDate"][:10]).isoformat()
            if day not in expected or day in result:
                raise ValueError("Unexpected or duplicate window date")
            item=admitted_row(endpoint,selector,day,row,digest)
            result[day]=(item,proof,row)
        if rows and not cached:
            with db:
                db.execute("INSERT INTO pages VALUES (?,?,?,?,?)",(endpoint,query,status,gzip.compress(raw),0))
        proofs.append(proof)
        if (meta is not None and page>=meta[0]) or (meta is None and len(rows)<size) or len(result)==len(days):
            return result,proofs
    raise ValueError("Window pagination did not terminate")


def fetch(db, client, endpoint, selector, day, *, evidence=None, recheck=False):
    as_day=date.fromisoformat(day)
    params=daily_query(endpoint,selector,day)
    query=campaign.encode(params)
    archived=None if recheck else db.execute("SELECT status,raw FROM pages WHERE endpoint=? AND query=?",(endpoint,query)).fetchone()
    if archived:
        status,raw=archived[0],gzip.decompress(archived[1])
    else:
        response=client.request(endpoint,query=params)
        status,raw=response.status_code,response.content
    body=json.loads(raw) if status==200 else None
    rows,meta=campaign.validate(body,params,status,endpoint)
    proof=sha256(raw).hexdigest()
    if evidence is not None:
        evidence.update(http_status=status,sha256=proof,archived=bool(archived),body_bytes=len(raw),
                        pagination=meta,observed_dates=[str(row.get("tradingDate",""))[:10] for row in rows])
    if (meta is not None and meta[0]>1) or len(rows)>1:
        raise ValueError("Unexpected EOD pagination")
    if not rows:
        return None
    admitted=admitted_row(endpoint,selector,day,rows[0],proof)
    if not archived and not recheck:
        with db:
            db.execute("INSERT INTO pages VALUES (?,?,?,?,?)",(endpoint,query,status,gzip.compress(raw),0))
    return admitted
